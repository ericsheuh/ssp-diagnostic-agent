"""Build answer tables in code, straight from the MCP tool results.

Claude decides WHAT to show (publisher, date, metrics) by writing a marker line;
the numbers themselves never pass through the model.

  TABLE: P02 | 2026-11-20 | revenue, ad requests, bids, win rate
  REPORT: P03 | 7
  PORTFOLIO: 30
  CHART: P08 | 30      (pulled out by extract_charts; the app draws it)
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from typing import Callable

# metric name -> (field in get_bid_funnel output, display kind, row label)
METRICS = {
    "revenue": ("avg_daily_revenue", "money", "Revenue"),
    "ad requests": ("avg_daily_requests_sent", "count", "Ad requests"),
    "requests": ("avg_daily_requests_sent", "count", "Ad requests"),
    "bids": ("avg_daily_bids", "count", "Bids"),
    "wins": ("avg_daily_wins", "count", "Wins"),
    "impressions": ("avg_daily_impressions", "count", "Impressions"),
    "bid rate": ("bid_rate_pct", "rate", "Bid rate"),
    "win rate": ("win_rate_pct", "rate", "Win rate"),
    "ecpm": ("ecpm", "ecpm", "eCPM"),
}
REPORT_METRICS = ["revenue", "impressions", "ecpm", "bid rate", "win rate"]
MARKER = re.compile(r"^[ \t>*_`]*(TABLE|REPORT|PORTFOLIO):\s*(.+?)[ \t*_`]*$", re.MULTILINE)
CHART_MARKER = re.compile(r"^[ \t>*_`]*CHART:\s*(.+?)[ \t*_`]*$", re.MULTILINE)
SPLIT_PTS = -10  # publishers this far below the market median (or with a shift date) get their own row


def _fmt(v, kind: str) -> str:
    if v is None:
        return "n/a"
    if kind == "money":
        return f"${v:,.0f}"
    if kind == "ecpm":
        return f"${v:,.2f}"
    if kind == "rate":
        return f"{v:.0f}%"
    if v >= 1_000_000:
        return f"{v / 1_000_000:.2f}M"
    if v >= 1_000:
        return f"{v / 1_000:.0f}K"
    return f"{v:,.0f}"


def _change(a, b, kind: str) -> str:
    if a is None or b is None:
        return "n/a"
    # whole numbers, with one decimal for moves under 1 so small changes don't round to zero
    def num(x: float) -> str:
        if round(x, 1) == 0:
            return "0"
        return f"{x:+.1f}" if abs(x) < 1 else f"{x:+.0f}"

    if kind == "rate":
        return f"{num(b - a)} pts"
    if a == 0:
        return "0%" if b == 0 else "new"
    return f"{num((b / a - 1) * 100)}%"


def _exact_change(a, b, kind: str) -> dict:
    """Unrounded change for the CSV download (2 decimals)."""
    if a is None or b is None:
        return {"change": None, "change_unit": ""}
    if kind == "rate":
        return {"change": round(b - a, 2), "change_unit": "pts"}
    return {"change": round((b / a - 1) * 100, 2) if a else None, "change_unit": "%"}


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return buf.getvalue()


def _short(window: str) -> str:
    """'2026-11-13 to 2026-11-19' -> 'Nov 13 to 19'."""
    a, b = (date.fromisoformat(x.strip()) for x in window.split(" to "))
    end = f"{b.day}" if a.month == b.month else f"{b:%b} {b.day}"
    return f"{a:%b} {a.day} to {end}"


def _split_metric(name: str) -> tuple[str, str]:
    """'DSP Bravo bids' -> ('DSP Bravo', 'bids'); 'win rate' -> ('', 'win rate')."""
    low = name.strip().lower()
    for m in sorted(METRICS, key=len, reverse=True):
        if low == m or low.endswith(" " + m):
            return name.strip()[: len(low) - len(m)].strip(), m
    raise ValueError(f"unknown metric: {name}")


def _find_group(groups: dict, wanted: str) -> str:
    w = wanted.lower()
    for g in groups:
        if g.lower() == w or g.lower().startswith(w + " ") or g.lower().startswith(w + "("):
            return g
    raise ValueError(f"no buyer or deal called {wanted}")


def build_table(call_tool: Callable[[str, dict], dict], publisher: str, around: str | None,
                days: int, metrics: list[str], report: bool = False) -> str:
    cache: dict[str, dict] = {}

    def funnel(by: str) -> dict:
        if by not in cache:
            args = {"publisher": publisher, "days": days, "by": by}
            if around:
                args["around_date"] = around
            cache[by] = call_tool("get_bid_funnel", args)
        return cache[by]

    rows, raw = [], []
    for name in metrics:
        try:
            group, m = _split_metric(name)
        except ValueError:  # a metric the table can't show (e.g. page views): skip the row, keep the table
            continue
        field, kind, label = METRICS[m]
        if group:
            by = "deal" if group.upper().startswith("EZ-D-") else "dsp"
            f = funnel(by)
            g = _find_group(f["groups"], group)
            a, b = f["groups"][g]["before"][field], f["groups"][g]["after"][field]
            label = f"{g.split(' (')[0]} {label.lower() if label != 'eCPM' else label}"
        else:
            f = funnel("dsp")
            a, b = f["total"]["before"][field], f["total"]["after"][field]
        rows.append(f"| {label} | {_fmt(a, kind)} | {_fmt(b, kind)} | {_change(a, b, kind)} |")
        raw.append({"metric": label, "before": a, "after": b, **_exact_change(a, b, kind)})

    if not rows:
        raise ValueError("no supported metrics")
    f = funnel("dsp")
    if report:
        head = f"| Daily average | Prior {days} days | Last {days} days | Change |"
    else:
        head = "| Daily average | Week before | Week after | Change |" if days == 7 else \
               f"| Daily average | {days} days before | {days} days after | Change |"
    source = f"*Pulled from the data: {_short(f['before_window'])} vs {_short(f['after_window'])}.*"
    for r in raw:
        r.update(publisher=f["publisher"], before_window=f["before_window"], after_window=f["after_window"])
    return "\n".join([head, "|---|---:|---:|---:|", *rows]) + "\n\n" + source, raw


def _short_date(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x:%b} {x.day}"


def build_portfolio(call_tool: Callable[[str, dict], dict], days: int) -> str:
    data = call_tool("get_portfolio_trends", {"days": days})
    pubs = data["publishers"]
    split = [p for p in pubs if p["shift_dates"] or (p["gap_vs_market_pts"] or 0) <= SPLIT_PTS]
    rest = [p for p in pubs if p not in split]
    rows, raw = [], []
    for p in pubs:
        raw.append({"publisher": p["name"], "prior_avg_daily_revenue": p["avg_daily_revenue_prior"],
                    "last_avg_daily_revenue": p["avg_daily_revenue_last"], "change_pct": p["change_pct"],
                    "gap_vs_market_pts": p["gap_vs_market_pts"],
                    "split_dates": " ".join(s["date"] for s in p["shift_dates"]),
                    "prior_window": data["prior_window"], "last_window": data["last_window"]})
    for p in split:
        dates = ", ".join(_short_date(s["date"]) for s in p["shift_dates"]) or "gradual"
        rows.append(f"| {p['name']} | {_fmt(p['avg_daily_revenue_prior'], 'money')} | "
                    f"{_fmt(p['avg_daily_revenue_last'], 'money')} | "
                    f"{_change(p['avg_daily_revenue_prior'], p['avg_daily_revenue_last'], 'money')} | {dates} |")
    if rest:
        prior = sum(p["avg_daily_revenue_prior"] for p in rest)
        last = sum(p["avg_daily_revenue_last"] for p in rest)
        rows.append(f"| Other {len(rest)} publishers (combined) | {_fmt(prior, 'money')} | {_fmt(last, 'money')} | "
                    f"{_change(prior, last, 'money')} | none |")
    head = f"| Publisher (daily revenue) | Prior {days} days | Last {days} days | Change | Split from market |"
    m = data["market_median_change_pct"]
    source = (f"*Pulled from the data: {_short(data['prior_window'])} vs {_short(data['last_window'])}. "
              f"Market median change: {m:+.0f}%.*" if m is not None else "")
    return "\n".join([head, "|---|---:|---:|---:|---|", *rows]) + "\n\n" + source, raw


def extract_charts(text: str) -> tuple[str, list[tuple[str, int]]]:
    """Pull CHART: lines out of the answer. Returns the text without them and (publisher, days) pairs."""
    charts = []
    for body in CHART_MARKER.findall(text):
        parts = [p.strip() for p in body.split("|")]
        n = int(re.sub(r"\D", "", parts[1]) or 30) if len(parts) > 1 else 30
        charts.append((parts[0], 7 if n <= 14 else 30))
    return re.sub(r"\n{3,}", "\n\n", CHART_MARKER.sub("", text)).strip(), charts


def render_markers(text: str, call_tool: Callable[[str, dict], dict]) -> str:
    """Replace each TABLE:/REPORT:/PORTFOLIO: line with a table built from the data (or drop it on error)."""
    return render_markers_with_data(text, call_tool)[0]


def render_markers_with_data(text: str, call_tool: Callable[[str, dict], dict]) -> tuple[str, list[dict]]:
    """Like render_markers, plus the exact numbers behind each table:
    [{"name": "...", "csv": "..."}] for download buttons."""
    downloads = []

    def keep(md_raw: tuple[str, list[dict]], name: str) -> str:
        md, raw = md_raw
        downloads.append({"name": name, "csv": to_csv(raw)})
        return "\n" + md + "\n"

    def repl(match: re.Match) -> str:
        kind, body = match.group(1), match.group(2)
        try:
            parts = [p.strip() for p in body.split("|")]
            if kind == "PORTFOLIO":
                days = int(re.sub(r"\D", "", parts[0]) or 30)
                return keep(build_portfolio(call_tool, days), f"publisher_trends_{days}d")
            if kind == "REPORT":
                days = int(re.sub(r"\D", "", parts[1]) or 7) if len(parts) > 1 else 7
                return keep(build_table(call_tool, parts[0], None, days, REPORT_METRICS, report=True),
                            f"report_{parts[0]}_{days}d")
            metrics = [m for m in re.split(r",\s*", parts[2]) if m]
            return keep(build_table(call_tool, parts[0], parts[1], 7, metrics), f"diagnosis_{parts[0]}_{parts[1]}")
        except Exception:  # noqa: BLE001  a bad marker should never break the answer
            return ""
    return re.sub(r"\n{3,}", "\n\n", MARKER.sub(repl, text)).strip(), downloads
