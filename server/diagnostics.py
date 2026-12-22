"""Deal health diagnostics over the synthetic Exchange Z database.

Every function returns plain dicts of numbers so Claude can cite evidence.
Dates are ISO strings. "Today" is the database's as-of date, not the real date.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "ssp.db"


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _load() -> dict:
    con = sqlite3.connect(DB_PATH)
    data = {
        "ssp": pd.read_sql("SELECT * FROM ssp", con).iloc[0].to_dict(),
        "publishers": pd.read_sql("SELECT * FROM publishers", con),
        "deals": pd.read_sql("SELECT * FROM deals", con),
        "supply": pd.read_sql("SELECT * FROM daily_supply", con, parse_dates=["date"]),
        "funnel": pd.read_sql("SELECT * FROM bid_funnel", con, parse_dates=["date"]),
        "changes": pd.read_sql("SELECT * FROM change_log", con),
    }
    con.close()
    return data


def ssp_info() -> dict:
    return _load()["ssp"]


def as_of() -> date:
    return date.fromisoformat(ssp_info()["as_of_date"])


def roster() -> list[dict]:
    return _load()["publishers"].to_dict("records")


def resolve_publisher(query: str) -> dict:
    """Find a publisher by ID (P02), name or domain, case-insensitive, partial match ok."""
    q = query.strip().lower()
    pubs = roster()
    for key in ("publisher_id", "domain", "name"):
        for p in pubs:
            if str(p[key]).lower() == q:
                return p
    hits = [p for p in pubs if q in p["name"].lower() or q in p["domain"].lower()]
    if len(hits) == 1:
        return hits[0]
    names = ", ".join(f"{p['publisher_id']} {p['name']}" for p in (hits or pubs))
    raise ValueError(f"Could not match '{query}' to one publisher. Options: {names}")


def _pct(before: float | None, after: float | None) -> float | None:
    if not before or after is None:
        return None
    return round(float((after / before - 1) * 100), 1)


def _window(end: date, days: int) -> tuple[pd.Timestamp, pd.Timestamp]:
    return pd.Timestamp(end - timedelta(days=days - 1)), pd.Timestamp(end)


def _daily_revenue() -> pd.DataFrame:
    f = _load()["funnel"]
    return f.groupby(["date", "publisher_id"]).revenue.sum().unstack()


@lru_cache(maxsize=1)
def _market_benchmark() -> tuple[pd.DataFrame, pd.Series, tuple]:
    """Indexed revenue per publisher plus a robust market median.

    Pass 1 uses every publisher. Publishers with a large step change against that
    median are set aside, and pass 2 recomputes the median from the rest, so a few
    broken publishers can't drag the benchmark down.
    """
    import numpy as np
    rev = _daily_revenue()
    idx = rev / rev.iloc[:28].mean()
    excluded: list[str] = []
    for _ in range(5):  # repeat until the set of set-aside publishers stops changing
        keep = [c for c in idx.columns if c not in excluded] or list(idx.columns)
        market = idx[keep].median(axis=1)
        new_excluded = []
        for pid in idx.columns:
            x = np.log((idx[pid] / market).clip(lower=1e-6)).to_numpy()
            sigma = max(np.median(np.abs(np.diff(x))) / 0.6745 / np.sqrt(2), 0.01)
            k, score, diff = _split_score(x, sigma, 3)
            if k is not None and score >= 8 and np.expm1(diff) <= -0.15:  # clear drops only
                new_excluded.append(pid)
        if new_excluded == excluded:
            break
        excluded = new_excluded
    keep = [c for c in idx.columns if c not in excluded] or list(idx.columns)
    return idx, idx[keep].median(axis=1), tuple(excluded)


# ---------------------------------------------------------------------------
# Trends
# ---------------------------------------------------------------------------
def revenue_trend(publisher: str, days: int = 30) -> dict:
    p = resolve_publisher(publisher)
    pid = p["publisher_id"]
    rev = _daily_revenue()[pid]
    end = as_of()
    start, stop = _window(end, days)
    cur = rev.loc[start:stop]
    prev = rev.loc[start - pd.Timedelta(days=days):start - pd.Timedelta(days=1)]
    weekly = cur.resample("W-MON", label="left", closed="left").sum().round(0)
    return {
        "publisher": f"{pid} {p['name']}",
        "as_of": end.isoformat(),
        "period": f"{start.date()} to {stop.date()}",
        "total_revenue": round(cur.sum(), 0),
        "prior_period_revenue": round(prev.sum(), 0),
        "change_vs_prior_pct": _pct(prev.sum(), cur.sum()),
        "avg_daily_revenue": round(cur.mean(), 0),
        "weekly_revenue": {str(k.date()): v for k, v in weekly.items()},
        "daily_revenue": {str(k.date()): round(v, 2) for k, v in cur.items()},
        "note": "Use find_revenue_shifts to locate the date of a drop and compare_to_market to rule out seasonality.",
    }


def traffic_trend(publisher: str, days: int = 30) -> dict:
    p = resolve_publisher(publisher)
    s = _load()["supply"]
    s = s[s.publisher_id == p["publisher_id"]].set_index("date")
    start, stop = _window(as_of(), days)
    cur = s.loc[start:stop]
    weekly = cur.resample("W-MON", label="left", closed="left")[["page_views", "ad_requests"]].mean().round(0)
    return {
        "publisher": f"{p['publisher_id']} {p['name']}",
        "period": f"{start.date()} to {stop.date()}",
        "avg_daily_page_views_by_week": {str(k.date()): int(v) for k, v in weekly.page_views.items()},
        "avg_daily_ad_requests_by_week": {str(k.date()): int(v) for k, v in weekly.ad_requests.items()},
        "daily_page_views": {str(k.date()): int(v) for k, v in cur.page_views.items()},
    }


def _split_score(x: "np.ndarray", sigma: float, min_seg: int):
    """Best single split of x: returns (index, score, mean_diff). Score is a t-like statistic."""
    import numpy as np
    n = len(x)
    best = (None, 0.0, 0.0)
    csum = np.cumsum(x)
    total = csum[-1]
    for k in range(min_seg, n - min_seg + 1):
        left = csum[k - 1] / k
        right = (total - csum[k - 1]) / (n - k)
        score = abs(right - left) * np.sqrt(k * (n - k) / n) / sigma
        if score > best[1]:
            best = (k, score, right - left)
    return best


def find_revenue_shifts(publisher: str, min_change_pct: float = 7.0, min_score: float = 6.0) -> dict:
    """Find dates where this publisher's revenue moved differently from the market.

    Divides the publisher's daily revenue by the median publisher (indexed), so
    market-wide seasonality and weekday patterns cancel out, then finds step
    changes with binary segmentation. A shift is kept only if it is large
    (min_change_pct) and clearly above day-to-day noise (min_score).
    """
    import numpy as np
    p = resolve_publisher(publisher)
    pid = p["publisher_id"]
    idx, market, _excluded = _market_benchmark()
    log_ratio = np.log((idx[pid] / market).clip(lower=1e-6))
    x = log_ratio.to_numpy()
    sigma = max(np.median(np.abs(np.diff(x))) / 0.6745 / np.sqrt(2), 0.01)

    found = []

    def segment(lo: int, hi: int, depth: int):
        if depth > 3 or hi - lo < 4:
            return
        k, score, diff = _split_score(x[lo:hi], sigma, 2)
        if k is None or score < min_score or abs(np.expm1(diff)) * 100 < min_change_pct:
            return
        found.append(lo + k)
        segment(lo, lo + k, depth + 1)
        segment(lo + k, hi, depth + 1)

    segment(0, len(x), 0)
    found.sort()
    bounds = [0] + found + [len(x)]
    shifts = []
    for i, k in enumerate(found):
        before = x[bounds[i]:k].mean()
        after = x[k:bounds[i + 2]].mean()
        shifts.append({"date": str(log_ratio.index[k].date()),
                       "change_vs_market_pct": round(float(np.expm1(after - before)) * 100, 1)})

    end = pd.Timestamp(as_of())
    cut = end - pd.Timedelta(days=30)
    pub_chg = _pct(idx[pid].loc[cut - pd.Timedelta(days=29):cut].mean(), idx[pid].loc[cut + pd.Timedelta(days=1):].mean())
    mkt_chg = _pct(market.loc[cut - pd.Timedelta(days=29):cut].mean(), market.loc[cut + pd.Timedelta(days=1):].mean())
    return {
        "publisher": f"{pid} {p['name']}",
        "method": ("Publisher revenue divided by the median publisher, so market-wide seasonality "
                   "cancels out; step changes found with binary segmentation."),
        "publisher_specific_shifts": shifts,
        "interpretation": ("No publisher-specific shift: movement matches the market (likely seasonality)."
                           if not shifts else
                           "Each shift is a date where this publisher diverged from the market. Investigate "
                           "traffic, bid funnel and change log around each date."),
        "last_30d_vs_prior_30d_pct": {"publisher": pub_chg, "market_median": mkt_chg},
    }


def exchange_overview(days: int = 30) -> dict:
    """Exchange-wide totals: daily revenue for the last N days, and revenue, ad requests, fill rate
    (impressions / ad requests) and eCPM for the last 7 days vs the prior 7."""
    f = _load()["funnel"]
    daily = f.groupby("date")[["revenue", "impressions"]].sum()
    daily["ad_requests"] = _load()["supply"].groupby("date").ad_requests.sum()
    end = pd.Timestamp(as_of())
    start, stop = _window(as_of(), days)
    cur7 = daily.loc[end - pd.Timedelta(days=6):end]
    prev7 = daily.loc[end - pd.Timedelta(days=13):end - pd.Timedelta(days=7)]

    def ecpm(x):
        return round(float(x.revenue.sum() / x.impressions.sum() * 1000), 2) if x.impressions.sum() else None

    def summary(x):
        req = float(x.ad_requests.sum())
        return {"revenue": round(float(x.revenue.sum()), 0), "ecpm": ecpm(x), "ad_requests": int(req),
                "impressions": int(x.impressions.sum()),
                "fill_rate_pct": round(float(x.impressions.sum() / req * 100), 1) if req else None}

    return {
        "as_of": end.date().isoformat(),
        "period": f"{start.date()} to {stop.date()}",
        "daily_revenue": {str(k.date()): round(float(v), 2) for k, v in daily.revenue.loc[start:stop].items()},
        "last_7_days": summary(cur7),
        "prior_7_days": summary(prev7),
        "revenue_change_pct": _pct(prev7.revenue.sum(), cur7.revenue.sum()),
    }


def portfolio_trends(days: int = 30) -> dict:
    """Every publisher's average daily revenue, last N days vs the prior N days, plus the dates
    in that window where it split from the market. One call instead of 15."""
    rev = _daily_revenue()
    start, stop = _window(as_of(), days)
    prev_lo, prev_hi = start - pd.Timedelta(days=days), start - pd.Timedelta(days=1)
    rows = []
    for p in roster():
        pid = p["publisher_id"]
        cur, prev = rev[pid].loc[start:stop].mean(), rev[pid].loc[prev_lo:prev_hi].mean()
        shifts = [s for s in find_revenue_shifts(pid)["publisher_specific_shifts"]
                  if pd.Timestamp(s["date"]) >= prev_lo]
        rows.append({"publisher_id": pid, "name": p["name"], "vertical": p["vertical"],
                     "avg_daily_revenue_prior": round(float(prev), 2),
                     "avg_daily_revenue_last": round(float(cur), 2),
                     "change_pct": _pct(prev, cur), "shift_dates": shifts})
    changes = sorted(r["change_pct"] for r in rows if r["change_pct"] is not None)
    median = changes[len(changes) // 2] if changes else None
    for r in rows:
        r["gap_vs_market_pts"] = (round(r["change_pct"] - median, 1)
                                  if r["change_pct"] is not None and median is not None else None)
    rows.sort(key=lambda r: (r["gap_vs_market_pts"] is None, r["gap_vs_market_pts"] or 0))
    return {
        "prior_window": f"{prev_lo.date()} to {prev_hi.date()}",
        "last_window": f"{start.date()} to {stop.date()}",
        "market_median_change_pct": median,
        "publishers": rows,
        "interpretation": ("Partners far below the market median with a shift date in the window have a "
                           "partner-specific problem; the rest are moving with the market."),
    }


def compare_to_market(publisher: str, around_date: str | None = None, days: int = 7) -> dict:
    """Publisher's revenue change vs every other publisher over the same windows."""
    p = resolve_publisher(publisher)
    pid = p["publisher_id"]
    rev = _daily_revenue()
    pre, post = _pre_post(around_date, days)
    chg = ((rev.loc[post[0]:post[1]].mean() / rev.loc[pre[0]:pre[1]].mean()) - 1) * 100
    _idx, _mkt, excluded = _market_benchmark()
    others = chg.drop([pid, *[e for e in excluded if e != pid]])
    return {
        "publisher": f"{pid} {p['name']}",
        "before_window": f"{pre[0].date()} to {pre[1].date()}",
        "after_window": f"{post[0].date()} to {post[1].date()}",
        "publisher_revenue_change_pct": round(float(chg[pid]), 1),
        "market_median_change_pct": round(float(others.median()), 1),
        "gap_vs_market_pts": round(float(chg[pid] - others.median()), 1),
        "publishers_down_more_than_20pct": int((chg < -20).sum()),
        "total_publishers": int(len(chg)),
        "interpretation": ("In line with the market: likely seasonality or market-wide demand."
                           if abs(chg[pid] - others.median()) < 10 else
                           "Diverges from the market: likely a publisher-specific cause."),
    }


# ---------------------------------------------------------------------------
# Funnel and change log
# ---------------------------------------------------------------------------
def _pre_post(around_date: str | None, days: int):
    if around_date:
        d = pd.Timestamp(around_date)
        pre = (d - pd.Timedelta(days=days), d - pd.Timedelta(days=1))
        post = (d + pd.Timedelta(days=1), d + pd.Timedelta(days=days))
    else:
        end = pd.Timestamp(as_of())
        post = (end - pd.Timedelta(days=days - 1), end)
        pre = (post[0] - pd.Timedelta(days=days), post[0] - pd.Timedelta(days=1))
    return pre, post


def _funnel_summary(df: pd.DataFrame, n_days: int) -> dict:
    sent, bids, wins = df.requests_sent.sum(), df.bids.sum(), df.wins.sum()
    imps, rev = df.impressions.sum(), df.revenue.sum()
    return {
        "avg_daily_requests_sent": int(sent / n_days),
        "avg_daily_bids": int(bids / n_days),
        "avg_daily_wins": int(wins / n_days),
        "avg_daily_impressions": int(imps / n_days),
        "avg_daily_revenue": round(rev / n_days, 2),
        "bid_rate_pct": round(bids / sent * 100, 2) if sent else None,
        "win_rate_pct": round(wins / bids * 100, 2) if bids else None,
        "ecpm": round(rev / imps * 1000, 2) if imps else None,
    }


def bid_funnel(publisher: str, around_date: str | None = None, days: int = 7, by: str = "dsp") -> dict:
    """Before/after bid funnel, split by DSP or by deal (OPEN = open auction)."""
    p = resolve_publisher(publisher)
    pid = p["publisher_id"]
    f = _load()["funnel"]
    f = f[f.publisher_id == pid]
    pre, post = _pre_post(around_date, days)
    key = "deal_id" if by == "deal" else "dsp"

    def summarize(lo, hi):
        part = f[f.date.between(lo, hi)]
        n = part.date.nunique() or 1
        total = _funnel_summary(part, n)
        groups = {}
        for g, sub in part.groupby(key):
            label = g if key == "dsp" else (g if g == "OPEN" else f"{g} ({sub.dsp.iloc[0]})")
            groups[label] = _funnel_summary(sub, n)
        return total, groups

    t_pre, g_pre = summarize(*pre)
    t_post, g_post = summarize(*post)

    def changes(a, b):
        return {k: _pct(a[k], b[k]) for k in ("avg_daily_requests_sent", "avg_daily_bids",
                                               "avg_daily_wins", "avg_daily_revenue",
                                               "bid_rate_pct", "win_rate_pct")}

    return {
        "publisher": f"{pid} {p['name']}",
        "before_window": f"{pre[0].date()} to {pre[1].date()}",
        "after_window": f"{post[0].date()} to {post[1].date()}",
        "split_by": key,
        "total": {"before": t_pre, "after": t_post, "change_pct": changes(t_pre, t_post)},
        "groups": {g: {"before": g_pre.get(g), "after": g_post.get(g),
                       "change_pct": changes(g_pre[g], g_post[g]) if g in g_pre and g in g_post else None}
                   for g in sorted(set(g_pre) | set(g_post))},
        "how_to_read": ("Requests down + bid/win rates flat = traffic. Requests flat + bids down across "
                        "all DSPs = authorization (check ads.txt). Bids flat + win rate down = floor. "
                        "One DSP's requests capped = QPS limit. One DSP's wins near zero = block. "
                        "One deal at zero = deal ended or paused."),
    }


def change_log(publisher: str, days: int = 60) -> dict:
    p = resolve_publisher(publisher)
    c = _load()["changes"]
    since = (as_of() - timedelta(days=days)).isoformat()
    rows = c[(c.publisher_id == p["publisher_id"]) & (c.date >= since)].sort_values("date")
    deals = _load()["deals"]
    pub_deals = deals[deals.publisher_id == p["publisher_id"]].to_dict("records")
    return {
        "publisher": f"{p['publisher_id']} {p['name']}",
        "since": since,
        "changes": rows[["date", "change_type", "detail"]].to_dict("records"),
        "deals": pub_deals,
        "open_auction_floor_cpm_at_setup": p["open_auction_floor_cpm"],
    }


# ---------------------------------------------------------------------------
# Fix messages
# ---------------------------------------------------------------------------
def draft_fix_message(publisher: str, issue: str) -> dict:
    """Templates for the common authorization fixes, with the exact ads.txt line."""
    p = resolve_publisher(publisher)
    ssp = ssp_info()
    line = f"{ssp['domain']}, {p['seller_account_id']}, {p['ads_txt_relationship']}, ez7f3a9c"
    issue = issue.lower()
    if issue in ("missing", "ads_txt_line_removed", "wrong_account_id", "ads_txt_wrong_account_id"):
        problem = ("our line is no longer in your ads.txt file" if "missing" in issue or "removed" in issue
                   else "the Exchange Z line in your ads.txt file has the wrong account ID")
        return {
            "recipient": f"Publisher ad ops ({p['domain']})",
            "type": "external email",
            "subject": f"Action needed: update ads.txt on {p['domain']}",
            "body": (f"Hi team,\n\nWe noticed {problem}, so buyers are treating your inventory on "
                     f"Exchange Z as unauthorized and bids have dropped sharply.\n\nPlease add or correct "
                     f"this line in https://{p['domain']}/ads.txt:\n\n{line}\n\nBuyers usually re-crawl "
                     f"within a few days, and we'll confirm on our side once it's live.\n\nThanks,\n"
                     f"Exchange Z Publisher Success"),
            "exact_line": line,
        }
    if issue in ("sellers_json_mismatch", "type_mismatch", "sellers_json_type_mismatch"):
        return {
            "recipient": "Exchange Z supply ops (internal)",
            "type": "internal ticket",
            "subject": f"Fix sellers.json seller_type for {p['seller_account_id']} ({p['name']})",
            "body": (f"sellers.json lists {p['seller_account_id']} as INTERMEDIARY, but {p['domain']}'s "
                     f"ads.txt lists us as DIRECT and the account is owned by the publisher. Change "
                     f"seller_type to PUBLISHER. Buyers that cross-check both files (DSP Alpha and DSP "
                     f"Echo) cut bids about 60% since the mismatch appeared."),
            "exact_line": None,
        }
    raise ValueError("issue must be one of: missing, wrong_account_id, sellers_json_mismatch")
