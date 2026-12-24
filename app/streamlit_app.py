"""SSP Diagnostic Agent: Streamlit front end (terminal theme).

Tab 1, Publisher health: every publisher's ads.txt / sellers.json status (read straight
from the hosted MCP server, no AI) and an AI agent chat with preset prompts.
Tab 2, Real domain check: live authorization check on any real website.

Secrets (Streamlit Cloud) or .env (local): ANTHROPIC_API_KEY, MCP_URL,
MCP_SERVER_TOKEN, APP_PASSCODE.
Run locally: streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import asyncio
import hmac
import json
import os
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st

from datetime import date

from prompts import SYSTEM_PROMPT
from tables import extract_charts, render_markers_with_data, to_csv  # tables and charts are built from the data, not the model
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODEL = "claude-sonnet-5-5"
MCP_BETA = "mcp-client-2025-11-20"
MAX_QUESTIONS = 12  # per browser session
CHART_VERSION = 6  # bump to refresh cached chart data after changing what charts include
DATA_AS_OF = "Dec 21, 2026"  # last day in the synthetic data (data/generate_data.py AS_OF)
LINKEDIN_URL = "https://www.linkedin.com/in/ericshia/"
SITE_URL = "https://ericshia.com"
GITHUB_URL = "https://github.com/ericsheuh/ssp-diagnostic-agent"
ROLLOUT_URL = f"{GITHUB_URL}/blob/main/docs/ROLLOUT_PLAN.md"
SSP_OPTIONS = {"Index Exchange": "indexexchange.com", "PubMatic": "pubmatic.com",
               "Magnite": "rubiconproject.com", "OpenX": "openx.com"}
EXAMPLES = [("nytimes.com", "PubMatic"), ("cnn.com", "Index Exchange"), ("espn.com", "Magnite")]

# status code -> (status label, sort order)
STATUS = {
    "missing": ("MISSING", 0),
    "wrong_account_id": ("WRONG ID", 1),
    "label_conflict": ("LABEL CONFLICT", 2),
    "sellers_json_type_mismatch": ("SELLERS.JSON", 3),
    "sellers_json_not_listed": ("SELLERS.JSON", 4),
    "ads_txt_unavailable": ("NO FILE", 5),
    "reseller_only": ("RESELLER", 8),
    "pass": ("OK", 9),
}

# fixed demo prompts: (button label, prompt sent to the agent)
PRESETS = [
    ("Troubleshoot Velocity Auto", "Troubleshoot Velocity Auto Review: what's wrong, what's causing it, "
                                   "and how do we fix it?"),
    ("Trends in the last 30 days", "What revenue trends stand out across Exchange Z's publishers over the "
                                   "last 30 days? Which publishers are up, which are down, and is it the "
                                   "publisher or the whole market?"),
    ("Gridiron Pulse 7-day report", "Generate a performance report for Gridiron Pulse for the last 7 days"),
    ("Graph Coastline Travel revenue", "Graph Coastline Travel Co's revenue over the last 30 days"),
]

SELLERS_LABEL = {"consistent": "Match", "consistent_other_domain": "Match (parent company)",
                 "type_mismatch": "Mismatch", "not_listed": "Not in sellers.json"}


INTRO = ("Exchange Z sells ad space for 15 publishers. Use this agent to check each "
         "publisher's {ads} and {sellers} setup, and ask the chat about any publisher's performance.")

# Color-coded terms with a hover definition (dotted underline = hover for meaning)
ADS_DEF = ("ads.txt: a public file on a website listing the companies allowed to sell its ad space, "
           "with their account IDs")
SELLERS_DEF = ("sellers.json: a public file on an ad seller's website listing who owns each of its "
               "accounts, and whether they sell directly or as a middleman")
SPLIT_DEF = ("A day this publisher's revenue changed on its own while the other publishers didn't. "
             "That points to a cause specific to this publisher, like a price floor change, a blocked buyer "
             "or an ads.txt problem. Hover over the line on the chart to see the reason.")
ADS = (f'<span class="term term-ads" tabindex="0">ads.txt<sup class="term-q">?</sup>'
       f'<span class="term-tip">{ADS_DEF}</span></span>')
SELLERS = (f'<span class="term term-sellers" tabindex="0">sellers.json<sup class="term-q">?</sup>'
           f'<span class="term-tip">{SELLERS_DEF}</span></span>')

PRIMER = f"""
- **How ads get sold:** each time a page loads, its ad space is auctioned in a split second. Exchange Z
  (an **SSP**, supply-side platform) sells it; buying platforms (**DSPs**) bid for advertisers.
- **The setup problem:** buyers only bid on ad space they can verify. Two public files do that:
  {ADS} on the publisher's site (Riverton Ledger's says "Exchange Z may sell my ads, account EZ-10001")
  and {SELLERS} on Exchange Z's site ("account EZ-10001 belongs to Riverton Ledger"). If they're missing
  or disagree, most buyers stop bidding.
- **Why performance drops:**
  - **Less traffic:** fewer ad requests to sell.
  - **Price floor too high:** buyers bid less often or stop winning.
  - **Buyer capped:** a top buyer sees only a slice of the ad space.
  - **Buyer blocked:** a buyer's bids disappear overnight.
  - **Deal expired:** revenue from a private deal stops.
  - **Setup error (see above):** ads.txt or sellers.json is missing or wrong, so buyers stop trusting the ad space.
  - **Seasonal dip:** the whole market drops, not just this publisher.

<div class="db-footnote">Note: the data here is synthetic. 15 fictional publishers, each given one hidden
problem or none, through Dec 21, 2026. The Real domain check tab uses real, live websites.</div>
"""

DEPLOY = f"""
**Yes. Only the data connection changes.** The agent, its checks and this app stay the same.

<div class="flow">
<div class="node change">Your data warehouse<small>Snowflake, BigQuery, Vertica...</small><span class="tag c">changes</span></div><div class="arrow">&rarr;</div>
<div class="node">MCP server<small>13 diagnostic tools</small><span class="tag s">stays the same</span></div><div class="arrow">&rarr;</div>
<div class="node">Claude<small>the agent and its instructions</small><span class="tag s">stays the same</span></div><div class="arrow">&rarr;</div>
<div class="node">Where your team works<small>Slack, Claude Desktop, this web app</small><span class="tag s">stays the same</span></div>
</div>

- **Connect your data:** swap the synthetic database for read-only queries on your reporting tables.
- **Point the checks at your SSP:** the ads.txt and sellers.json checks already run on live sites (see Real domain check).
- **Choose where your team asks:** Slack, Claude Desktop, or a hosted page like this one.

<div class="db-note">Typical rollout: about 4 weeks, mostly data mapping and security review.
<a href="{ROLLOUT_URL}" target="_blank">Read the full rollout plan</a> &middot;
<a href="{LINKEDIN_URL}" target="_blank">Talk to Eric on LinkedIn</a></div>
"""

# Shown under the publishers table
GLOSSARY = f"""
| Status | What it means | How to resolve it |
| --- | --- | --- |
| <span style="color:#7ee787;font-weight:600">OK</span> | Exchange Z is listed correctly in the publisher's {ADS}, and Exchange Z's {SELLERS} agrees. | Nothing to do. |
| <span style="color:#d29922;font-weight:600">RESELLER</span> | The publisher is sold through a middleman. Allowed, just less direct. | Nothing required. A direct setup can earn more. |
| <span style="color:#ff7b72;font-weight:600">MISSING</span> | The publisher's {ADS} no longer lists Exchange Z, so buyers treat the ad space as unauthorized. | The publisher adds the Exchange Z line back to ads.txt. |
| <span style="color:#ff7b72;font-weight:600">WRONG ID</span> | Exchange Z is listed, but with the wrong account number. | The publisher corrects the account ID in ads.txt. |
| <span style="color:#ff7b72;font-weight:600">SELLERS.JSON</span> | {ADS} and Exchange Z's {SELLERS} describe the account differently. | Exchange Z corrects its sellers.json entry. |
| <span style="color:#ff7b72;font-weight:600">LABEL CONFLICT</span> | The publisher's {ADS} lists Exchange Z's account as both DIRECT and RESELLER. | The publisher keeps one line with the right label. |
| <span style="color:#ff7b72;font-weight:600">NO FILE</span> | The publisher's {ADS} couldn't be read: it's missing or isn't a plain text file. | The publisher publishes ads.txt at the root of its website. |
"""


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def secret(name: str) -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.getenv(name, "")


MCP_URL = secret("MCP_URL").rstrip("/")
MCP_TOKEN = secret("MCP_SERVER_TOKEN")
PASSCODE = secret("APP_PASSCODE")
API_KEY = secret("ANTHROPIC_API_KEY")
DAILY_CAP = int(secret("DAILY_QUESTION_CAP") or 150)  # all visitors combined


# ---------------------------------------------------------------------------
# MCP server calls (no AI)
# ---------------------------------------------------------------------------
def wake_server() -> bool:
    try:
        return httpx.get(f"{MCP_URL}/health", timeout=90).status_code == 200
    except httpx.HTTPError:
        return False


async def _call_tool_async(name: str, args: dict) -> dict:
    import httpx2  # the HTTP library the MCP SDK uses for its client
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

    client = create_mcp_http_client(headers={"Authorization": f"Bearer {MCP_TOKEN}"},
                                    timeout=httpx2.Timeout(120.0))
    async with client:
        async with streamable_http_client(f"{MCP_URL}/mcp", http_client=client) as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                res = await s.call_tool(name, args)
                if res.is_error:
                    raise RuntimeError(res.content[0].text if res.content else "tool error")
                data = res.structured_content or json.loads(res.content[0].text)
                return data.get("result", data) if isinstance(data, dict) else data


def call_tool(name: str, args: dict | None = None) -> dict:
    return asyncio.run(_call_tool_async(name, args or {}))


@st.cache_data(ttl=900, show_spinner=False)
def load_partners() -> pd.DataFrame:
    pubs = call_tool("list_publishers")["publishers"]
    sweep = call_tool("check_roster")
    found = {r["publisher"].split(" ", 1)[0]: (r["status"], r["explanation"])
             for r in sweep["issues"] + sweep["informational"]}
    rows = []
    for p in pubs:
        code, expl = found.get(p["publisher_id"], ("pass", "ads.txt and sellers.json agree."))
        label, order = STATUS.get(code, (code.upper(), 6))
        rows.append({"ID": p["publisher_id"], "Account": p["seller_account_id"],
                     "Publisher": p["name"], "Vertical": p["vertical"],
                     "Status": label, "Detail": expl, "_order": order})
    return pd.DataFrame(rows).sort_values(["_order", "ID"]).reset_index(drop=True)


@st.cache_resource
def _daily_usage() -> dict:
    """Shared by every visitor on this app instance (resets daily and when the app restarts)."""
    return {"day": None, "count": 0}


def daily_cap_reached() -> bool:
    u = _daily_usage()
    if u["day"] != date.today():
        u["day"], u["count"] = date.today(), 0
    return u["count"] >= DAILY_CAP


def count_daily_question() -> None:
    _daily_usage()["count"] += 1


# ---------------------------------------------------------------------------
# AI agent (Claude API + MCP connector)
# ---------------------------------------------------------------------------
def ask_agent(question: str) -> tuple[str, list[str], list[dict], list[dict]]:
    import anthropic

    client = anthropic.Anthropic(api_key=API_KEY)
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat[-6:]]
    resp = client.beta.messages.create(
        model=MODEL, max_tokens=2500, system=SYSTEM_PROMPT, betas=[MCP_BETA],
        mcp_servers=[{"type": "url", "url": f"{MCP_URL}/mcp", "name": "ssp",
                      "authorization_token": MCP_TOKEN}],
        tools=[{"type": "mcp_toolset", "mcp_server_name": "ssp"}],
        messages=history + [{"role": "user", "content": question}],
    )
    tools = [b.name for b in resp.content if b.type == "mcp_tool_use"]
    text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
    text, chart_specs = extract_charts(text)  # CHART: lines -> charts drawn from the data
    text, downloads = render_markers_with_data(text, call_tool)  # marker lines -> tables (and exact CSVs)
    charts = []
    for pub, days in chart_specs:
        try:
            charts.append(revenue_chart(pub, days))
        except Exception:  # noqa: BLE001  a bad chart request shouldn't break the answer
            pass
    return text or "No answer returned.", tools, charts, downloads


def period_summary(current: float, prior: float, days: int) -> str:
    """'Last 7 days: $91,782, -14.8% vs the prior 7' (period totals, same math as the cards)."""
    chg = f", {(current / prior - 1) * 100:+.1f}% vs the prior {days}" if prior else ""
    return f"Last {days} days: ${current:,.0f}{chg}"


def revenue_chart(publisher: str, days: int = 30) -> dict:
    """Pull daily revenue and the shift dates straight from the MCP server (no AI)."""
    trend = call_tool("get_revenue_trend", {"publisher": publisher, "days": days * 2})  # prior period too
    shifts = call_tool("find_revenue_shifts", {"publisher": publisher})["publisher_specific_shifts"]
    history = pd.Series(trend["daily_revenue"]).astype(float)
    history.index = pd.to_datetime(history.index)
    daily = history.iloc[-days:]
    trend["period"] = f"{daily.index.min().date()} to {daily.index.max().date()}"
    shifts = [x for x in shifts if pd.Timestamp(x["date"]) >= daily.index.min()]  # only shifts in view
    caption = f"{trend['publisher'].split(' ', 1)[1]}: daily revenue, {trend['period']}."
    if shifts:
        d0, d1 = pd.Timestamp(shifts[0]["date"]), pd.Timestamp(shifts[-1]["date"])
        before = daily[(daily.index < d0) & (daily.index >= d0 - pd.Timedelta(days=7))].mean()
        after = daily[(daily.index > d1) & (daily.index <= d1 + pd.Timedelta(days=7))].mean()
        when = f"{d0:%b %d}" if d0 == d1 else f"{d0:%b %d} and {d1:%b %d}"
        if before and after == after:
            caption += (f" Revenue went from about ${before:,.0f}/day before {d0:%b %d} to "
                        f"${after:,.0f}/day after {d1:%b %d} ({(after / before - 1) * 100:+.0f}%), "
                        f"with drops on {when}.")
    # hover notes: what happened on each red-line day (from the data, not the model)
    logged = {}
    if shifts:
        for c in call_tool("get_change_log", {"publisher": publisher, "days": days * 2 + 30})["changes"]:
            logged.setdefault(c["date"], []).append(c["detail"].split(" (")[0])
    notes = {}
    for x in shifts:
        pct = x["change_vs_market_pct"]
        notes[x["date"]] = {
            "reason": f"Revenue {'fell' if pct < 0 else 'rose'} {abs(pct):.0f}% vs other publishers",
            "what": "; ".join(logged[x["date"]]) if x["date"] in logged else "None. Ask the agent why.",
        }
    return {"daily": {k.strftime("%Y-%m-%d"): v for k, v in daily.items()},
            "summary": period_summary(daily.sum(), history.iloc[:-days].sum(), days),
            "shifts": [x["date"] for x in shifts], "notes": notes, "caption": caption,
            "name": f"revenue_{publisher.replace(' ', '_').lower()}_{days}d"}


def download_link(name: str, csv_text: str, key: str) -> None:
    st.download_button("Download data (CSV)", csv_text, file_name=f"{name}.csv", mime="text/csv",
                       key=key, type="tertiary", icon=":material/download:")


def chart_csv(chart: dict) -> str:
    notes = chart.get("notes") or {}
    return to_csv([{"date": d, "revenue": round(v, 2), "split_from_market": "yes" if d in notes else "",
                    "reason": notes.get(d, {}).get("reason", ""), "logged_change": notes.get(d, {}).get("what", "")}
                   for d, v in chart["daily"].items()])


def draw_chart(chart: dict, height: int = 240, key: str = "chart") -> None:
    import altair as alt
    df = pd.DataFrame({"date": pd.to_datetime(list(chart["daily"])), "revenue": list(chart["daily"].values())})
    shifts = set(pd.to_datetime(chart["shifts"]))
    df["Date"] = df.date.dt.strftime("%a, %b %d, %Y")
    df["Revenue"] = df.revenue.map(lambda v: f"${v:,.0f}")
    tips = ["Date", "Revenue"]
    notes = chart.get("notes") or {}
    df["Reason"] = [notes.get(d.strftime("%Y-%m-%d"), {}).get("reason", "") for d in df.date]
    df["Logged change"] = [notes.get(d.strftime("%Y-%m-%d"), {}).get("what", "") for d in df.date]

    n = len(df)
    ticks = {"interval": "day", "step": 1} if n <= 10 else {"interval": "day", "step": 2 if n <= 20 else 3}
    grid = {"labelColor": "#8b949e", "gridColor": "#1d232c"}
    x = alt.X("date:T", title=None, axis=alt.Axis(format="%b %d", tickCount=ticks, **grid))
    y = alt.Y("revenue:Q", title="Revenue ($/day)",
              axis=alt.Axis(titleColor="#8b949e", format="$,.0f", **grid))
    base = alt.Chart(df).encode(x=x)
    hover = alt.selection_point(fields=["date"], nearest=True, on="pointerover", clear="pointerout", empty=False)

    line = base.mark_line(color="#7ee787", strokeWidth=2).encode(y=y)
    # wide invisible bands catch the pointer anywhere above a day, so the tooltip is easy to hit
    catcher = base.mark_rule(strokeWidth=max(8, 360 // n), opacity=0).encode(
        tooltip=tips).add_params(hover)
    guide = base.mark_rule(color="#8b949e", strokeDash=[2, 3]).encode(
        opacity=alt.condition(hover, alt.value(0.8), alt.value(0)))
    dot = base.mark_point(filled=True, size=70, color="#7ee787", stroke="#0e1116", strokeWidth=2).encode(
        y=y, opacity=alt.condition(hover, alt.value(1), alt.value(0)))
    layers = [line, guide, dot, catcher]
    if shifts:
        rules = pd.DataFrame({"date": sorted(shifts)})
        layers.insert(1, alt.Chart(rules).mark_rule(color="#ff7b72", strokeDash=[4, 4]).encode(x="date:T"))
        # on red-line days a second band sits on top and adds the reason to the tooltip
        layers.append(alt.Chart(df[df.date.isin(shifts)]).mark_rule(strokeWidth=max(8, 360 // n), opacity=0)
                      .encode(x=x, tooltip=tips + ["Reason", "Logged change"]))
    if chart.get("summary"):
        st.markdown(f'<div class="db-status">{chart["summary"]}</div>', unsafe_allow_html=True)
    st.altair_chart(alt.layer(*layers).properties(height=height).configure_view(stroke=None)
                    .configure(background="transparent", font="monospace"), width="stretch")
    legend = '<span class="lg"><span class="sw sw-rev"></span>Daily revenue</span>'
    if shifts:
        legend += ('<span class="lg term" tabindex="0"><span class="sw sw-split"></span>Split from market'
                   f'<sup class="term-q">?</sup><span class="term-tip">{SPLIT_DEF}</span></span>')
    st.markdown(f'<div class="chart-legend">{legend}</div>', unsafe_allow_html=True)
    st.caption(chart["caption"])
    download_link(chart.get("name", "revenue"), chart_csv(chart), key=f"dl_{key}")


@st.cache_data(ttl=900, show_spinner=False)
def overview_data() -> dict:
    return call_tool("get_exchange_overview", {"days": 30})


@st.cache_data(ttl=900, show_spinner=False)
def overview_chart(publisher: str | None, days: int, version: int = CHART_VERSION) -> dict:
    """Chart data for the overview: the whole exchange, or one publisher with its shift dates.
    version is part of the cache key: bump CHART_VERSION when the chart data changes shape."""
    if publisher:
        return revenue_chart(publisher, days)
    ov = call_tool("get_exchange_overview", {"days": days * 2})  # prior period too
    keys = sorted(ov["daily_revenue"])
    daily = {k: ov["daily_revenue"][k] for k in keys[-days:]}
    prior = sum(ov["daily_revenue"][k] for k in keys[:-days])
    return {"daily": daily, "summary": period_summary(sum(daily.values()), prior, days), "shifts": [],
            "caption": f"Exchange Z: daily revenue across all 15 publishers, {keys[-days]} to {keys[-1]}."}


def _short_count(v: float) -> str:
    return f"{v / 1e6:.1f}M" if v >= 1e6 else f"{v / 1e3:.0f}K"


def overview_metrics(df: pd.DataFrame) -> None:
    ov = overview_data()
    last, prior = ov["last_7_days"], ov["prior_7_days"]
    n_fix = int((~df.Status.isin(["OK", "RESELLER"])).sum())

    def pct(a, b):
        return f"{(a / b - 1) * 100:+.1f}%" if b else ""

    cards = [
        ("Revenue", f"${last['revenue']:,.0f}", pct(last["revenue"], prior["revenue"]), None),
        ("Ad requests", _short_count(last["ad_requests"]), pct(last["ad_requests"], prior["ad_requests"]),
         "Times a publisher's page asked Exchange Z to sell an ad slot."),
    ]
    cards.append(("Fill rate", f"{last['fill_rate_pct']:.1f}%",
                  f"{last['fill_rate_pct'] - prior['fill_rate_pct']:+.1f} pts",
                  "Share of ad requests that ended up showing an ad (impressions / ad requests). "
                  "pts = percentage points."))
    cards.append(("eCPM", f"${last['ecpm']:.2f}", pct(last["ecpm"], prior["ecpm"]),
                  "Revenue per 1,000 ads shown: revenue / impressions x 1,000."))
    cols = st.columns(len(cards) + 1)
    for col, (label, value, delta, tip) in zip(cols, cards):
        col.metric(label, value, delta, help=tip, border=True)
    cols[-1].metric("Setup problems", f"{n_fix} of {len(df)}", "need a fix", delta_color="off", delta_arrow="off",
                    border=True, help="Publishers whose ads.txt or sellers.json setup needs fixing. See the table below.")


def overview_chart_panel(df: pd.DataFrame, height: int = 220) -> None:
    names = ["All publishers"] + sorted(df.Publisher)
    f1, f2, f3 = st.columns([2.2, 1.3, 2])
    view = f1.selectbox("View", names, key="ov_view", label_visibility="collapsed")
    period = f2.segmented_control("Period", ["7 days", "30 days"], default="30 days", key="ov_days",
                                  label_visibility="collapsed") or "30 days"
    pub = None if view == "All publishers" else view
    if pub:
        unlocked = st.session_state.unlocked
        ask = f"Why did {pub}'s revenue change over the last {period}? What's causing it and how do we fix it?"
        if f3.button("Ask the agent why", width="stretch", disabled=not unlocked,
                     help=ask if unlocked else "Unlock the AI agent first (enter the passcode under the AI Agent panel)."):
            st.session_state.pending_q = ask
    chart = overview_chart(pub, 7 if period == "7 days" else 30)
    chart = {**chart, "name": f"revenue_{(pub or 'all_publishers').replace(' ', '_').lower()}_{period.split()[0]}d"}
    draw_chart(chart, height, key="overview")


# ---------------------------------------------------------------------------
# Look and feel
# ---------------------------------------------------------------------------
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600&display=swap');
html, body, .stApp div, .stApp p, .stApp li, .stApp label, .stApp input, .stApp textarea,
.stApp button, .stApp code, .stApp td, .stApp th, .stApp a { font-family: 'JetBrains Mono', Menlo, Consolas, monospace; }
.stApp { background: #0e1116; }
.block-container { padding-top: 3rem; padding-bottom: 4.5rem; max-width: 1360px; }
/* footer: a status bar pinned to the bottom, same cells as the other two agents */
.db-footer { position: fixed; left: 0; right: 0; bottom: 0; z-index: 100; display: flex; background: #11161d;
  border-top: 1px solid #2a313c; font-size: 12px; line-height: 1.4; color: #8b949e; white-space: nowrap; }
.db-footer .cell { padding: 7px 14px; border-right: 1px solid #2a313c; }
.db-footer .cell:last-child { border-right: none; }
.db-footer .grow { flex: 1; overflow: hidden; text-overflow: ellipsis; }
.db-footer b { font-weight: 600; }
.db-footer a { color: #79c0ff; text-decoration: none; }
.db-footer a:hover, .db-footer a:focus-visible { text-decoration: underline; }
@media (max-width: 900px) { .db-footer .wide { display: none; } .db-footer .cell { padding: 7px 10px; } }
@media (max-width: 480px) { .db-footer { font-size: 11px; } .db-footer .cell { padding: 7px 0; flex: 1 1 auto;
  text-align: center; } }
.stApp p, .stApp li { font-size: 13.5px; line-height: 1.6; }
/* title */
.db-titlebar { border: 1px solid #2a313c; background: #11161d; padding: 8px 14px;
  font-size: 15px; font-weight: 500; color: #7ee787; }
.db-titlebar .cursor { display: inline-block; width: 8px; height: 15px; background: #7ee787;
  margin-left: 6px; vertical-align: -2px; animation: blink 1.1s steps(1) infinite; }
@keyframes blink { 50% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .db-titlebar .cursor { animation: none; } }
/* panel header as a SQL comment */
.db-viewhead { color: #8b949e; font-size: 12.5px; padding: 2px 0 6px 0; }
/* psql-style row count */
.db-status { color: #8b949e; font-size: 12.5px; padding: 6px 2px; }
.db-note { color: #8b949e; font-size: 12px; }
.term { font-weight: 600; cursor: help; position: relative; outline: none; }
.term-tip { display: none; position: absolute; left: 0; top: calc(100% + 6px); z-index: 1000; width: 300px;
  background: #1c2128; color: #c9d1d9; border: 1px solid #3d4450; border-radius: 4px; padding: 8px 10px;
  font-size: 12px; font-weight: 400; line-height: 1.45; white-space: normal; box-shadow: 0 4px 12px rgba(0,0,0,.5); }
.term:hover .term-tip, .term:focus .term-tip { display: block; }
.term-q { font-size: 9px; font-weight: 600; color: #8b949e; border: 1px solid #3d4450; border-radius: 50%;
  padding: 0 3px; margin-left: 2px; vertical-align: super; line-height: 1; }
.term-ads { color: #79c0ff; }
.term-sellers { color: #d2a8ff; }
.st-key-lock_b { border: 1px solid #6b5420; background: #14120d; border-radius: 4px;
  padding: 10px 14px 8px 14px; }
.lock-title { color: #d29922; font-size: 13px; font-weight: 600; }
.lock-sub { color: #8b949e; font-size: 12px; margin: 2px 0 4px 0; }
.lock-sub a { color: #79c0ff; }
.db-footnote { color: #8b949e; font-size: 12px; font-style: italic; margin-top: 4px; }
/* tabs: plain text, active underlined */
.stTabs [role="tablist"] { gap: 22px; border-bottom: 1px solid #2a313c; }
.stTabs [data-testid="stTab"] { background: transparent; border: none; padding: 6px 2px; color: #8b949e; }
.stTabs [data-testid="stTab"][aria-selected="true"] { color: #e6edf3; box-shadow: inset 0 -2px 0 #7ee787; }
.stTabs [data-testid="stTab"] p { font-size: 13px; }
/* buttons: flat, thin border */
div.stButton > button { background: transparent; color: #c9d1d9; border: 1px solid #2a313c;
  border-radius: 3px; font-size: 12.5px; min-height: 36px; }
div.stButton > button:hover { border-color: #7ee787; color: #7ee787; background: #11161d; }
.st-key-presets div.stButton > button { min-height: 28px; padding: 2px 10px; font-size: 12px; color: #8b949e; }
.st-key-presets div.stButton > button:hover { color: #7ee787; }
.st-key-presets [data-testid="stHorizontalBlock"], .st-key-presets [data-testid="stVerticalBlock"] { gap: 6px; }
/* chat */
[data-testid="stChatMessage"] { background: #11161d; border: 1px solid #2a313c; border-radius: 3px; }
/* user avatar inside the chat input, matching the chat's user icon */
[data-testid="stChatInput"] { position: relative; }
[data-testid="stChatInput"]::before { content: "face"; font-family: "Material Symbols Rounded";
  font-size: 20px; line-height: 1; color: #0e1117; background: rgb(242,145,154); border-radius: 8px;
  width: 32px; height: 32px; display: flex; align-items: center; justify-content: center;
  position: absolute; left: 10px; top: 50%; transform: translateY(-50%); z-index: 2; pointer-events: none;
  -webkit-font-feature-settings: "liga"; font-feature-settings: "liga"; }
[data-testid="stChatInputTextArea"] { padding-left: 46px !important; }
.st-key-pass_b [data-testid="stTextInputRootElement"] { position: relative; }
.st-key-pass_b [data-testid="stTextInputRootElement"]::before { content: "face"; font-family: "Material Symbols Rounded";
  font-size: 18px; line-height: 1; color: #0e1117; background: rgb(242,145,154); border-radius: 7px;
  width: 28px; height: 28px; display: flex; align-items: center; justify-content: center;
  position: absolute; left: 7px; top: 50%; transform: translateY(-50%); z-index: 2; pointer-events: none;
  -webkit-font-feature-settings: "liga"; font-feature-settings: "liga"; }
.st-key-pass_b input { padding-left: 44px !important; }
[data-testid="stExpander"] details { border-color: #2a313c; }
#vg-tooltip-element td.value { white-space: normal !important; max-width: 300px; }
.stApp [data-testid="stMetricValue"] p { font-size: 23px !important; font-weight: 600; line-height: 1.25;
  color: #e6edf3; }
[data-testid="stMetricLabel"] p { font-size: 13px !important; color: #8b949e; }
.flow { display: flex; align-items: stretch; gap: 10px; margin: 10px 0 14px 0; }
.flow .node { flex: 1; text-align: center; border: 1px solid #2a313c; background: #161b22; border-radius: 6px;
  padding: 9px 10px; font-size: 13px; line-height: 1.45; }
.flow .node small { display: block; color: #8b949e; font-size: 11.5px; margin-top: 3px; }
.flow .node.change { border-color: #d29922; background: #14120d; }
.flow .arrow { align-self: center; color: #8b949e; }
.flow .tag { display: inline-block; font-size: 10.5px; padding: 1px 7px; border-radius: 9px; margin-top: 6px; }
.flow .tag.c { background: #2b230f; color: #d29922; } .flow .tag.s { background: #10261a; color: #7ee787; }
.db-note a { color: #79c0ff; }
.chart-legend { display: flex; gap: 22px; font-size: 12px; color: #8b949e; margin: -6px 0 4px 2px; }
.chart-legend .lg { display: inline-flex; align-items: center; gap: 7px; }
.chart-legend .term { font-weight: 400; color: #8b949e; }
.sw { display: inline-block; width: 22px; height: 0; }
.sw-rev { border-top: 2px solid #7ee787; }
.sw-split { border-top: 2px dashed #ff7b72; }
.stApp code { color: #7ee787; background: #161b22; }
table { font-size: 12.5px; }
</style>
"""


def title_bar(text: str) -> None:
    st.markdown(f'<div class="db-viewhead">-- {text}</div>', unsafe_allow_html=True)


def status_color(val: str) -> str:
    if val == "OK":
        return "color:#7ee787"
    if val == "RESELLER":
        return "color:#d29922"
    return "color:#ff7b72"


# ---------------------------------------------------------------------------
# Tab 1: Publisher health
# ---------------------------------------------------------------------------
def partner_health_tab() -> None:
    st.markdown(INTRO.format(ads=ADS, sellers=SELLERS), unsafe_allow_html=True)
    st.markdown(f'<div class="db-note">Synthetic data through {DATA_AS_OF}.</div>', unsafe_allow_html=True)
    with st.expander("New to ad tech? Read this first"):
        st.markdown(PRIMER, unsafe_allow_html=True)
    with st.expander("Could this run on your company's data?"):
        st.markdown(DEPLOY, unsafe_allow_html=True)

    try:
        with st.spinner("Checking every publisher's ads.txt and sellers.json..."):
            df = load_partners()
    except Exception as e:  # noqa: BLE001
        st.error(f"Could not load publishers from the server: {e}")
        return

    n_ok = int((df.Status == "OK").sum())
    n_res = int((df.Status == "RESELLER").sum())
    n_fix = len(df) - n_ok - n_res
    title_bar("Exchange overview: last 7 days vs the prior 7")
    try:
        overview_metrics(df)
        overview_chart_panel(df)
    except Exception as e:  # noqa: BLE001  never let the overview take the whole page down
        st.warning("The exchange overview couldn't load from the server. The rest of the page still works.")
        st.caption(f"Details: {type(e).__name__}: {str(e)[:200]}")
    st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)

    left, right = st.columns([6, 7], gap="large")

    with left:
        title_bar("Publishers")
        grid = df[["Account", "Publisher", "Vertical", "Status"]].rename(columns={"Account": "ID"})
        st.dataframe(grid.style.map(status_color, subset=["Status"]),
                     hide_index=True, width="stretch", height=562,
                     column_config={"ID": st.column_config.TextColumn(width=82),
                                    "Publisher": st.column_config.TextColumn(width=205),
                                    "Vertical": st.column_config.TextColumn(width=86),
                                    "Status": st.column_config.TextColumn(width=120)})
        res_txt = f", {n_res} reseller" if n_res else ""
        st.markdown(f'<div class="db-status">({len(df)} rows) &nbsp; {n_ok} OK{res_txt}, {n_fix} need a fix</div>',
                    unsafe_allow_html=True)
        st.markdown('<div style="height:14px"></div>', unsafe_allow_html=True)
        title_bar("What the statuses mean")
        st.markdown(GLOSSARY, unsafe_allow_html=True)

    with right:
        title_bar("AI Agent")
        agent_panel(df)


def try_unlock(code: str) -> None:
    if PASSCODE and hmac.compare_digest(code, PASSCODE):
        st.session_state.unlocked = True
        st.rerun()
    st.error("That passcode didn't work.")


def lock_form(key: str, intro: bool = True) -> None:
    """Passcode box, Unlock button and the LinkedIn request link."""
    if intro:
        st.markdown('<div class="lock-title">Live AI answers are locked</div>'
                    '<div class="lock-sub">Enter the passcode to use the preset prompts and the chat.</div>',
                    unsafe_allow_html=True)
    c1, c2 = st.columns([3, 1])
    code = c1.text_input("Passcode", type="password", label_visibility="collapsed",
                         placeholder="Passcode", key=f"pass_{key}")
    if c2.button("Unlock", width="stretch", key=f"unlock_{key}"):
        try_unlock(code)
    st.markdown(f'<div class="lock-sub">No passcode? <a href="{LINKEDIN_URL}" target="_blank">'
                f'Request one from Eric Shia on LinkedIn</a></div>', unsafe_allow_html=True)


def agent_panel(df: pd.DataFrame) -> None:
    unlocked = st.session_state.unlocked

    # conversation (or the saved example while locked)
    convo = st.container(height=470)
    with convo:
        if not st.session_state.chat:
            sample = json.loads((Path(__file__).resolve().parent / "sample_diagnosis.json").read_text())
            if not unlocked:
                st.caption("Saved example of what the agent does. Enter the passcode below to ask "
                           "your own questions.")
            else:
                st.caption("Pick a prompt below or type your own question. Here's an example answer:")
            with st.chat_message("user"):
                st.markdown(sample["question"])
            with st.chat_message("assistant"):
                st.markdown(sample["answer"])
        for idx, m in enumerate(st.session_state.chat):
            with st.chat_message(m["role"]):
                st.markdown(m["content"])
                for j, d in enumerate(m.get("downloads") or []):
                    download_link(d["name"], d["csv"], key=f"dl_t_{idx}_{j}")
                for j, chart in enumerate(m.get("charts") or []):
                    draw_chart(chart, key=f"c_{idx}_{j}")

    # preset prompts: small chips above the chat bar
    clicked = None
    with st.container(key="presets"):
        cols = st.columns(2)
        for i, (label, prompt) in enumerate(PRESETS):
            if cols[i % 2].button(label, key=f"preset_{i}", width="stretch", disabled=not unlocked,
                                  help=prompt):
                clicked = prompt

    typed = None
    if unlocked:
        typed = st.chat_input("Ask the agent anything about Exchange Z's publishers")
    else:
        with st.container(key="lock_b"):
            lock_form("b")
    question = clicked or typed or st.session_state.pop("pending_q", None)
    counter = st.empty()  # filled at the end, after this run's question is counted

    def show_counter():
        counter.markdown(f'<div class="db-note">{MAX_QUESTIONS - st.session_state.asked} of {MAX_QUESTIONS} '
                         f'questions left this session</div>', unsafe_allow_html=True)

    if not unlocked:
        return

    if st.session_state.chat:
        if st.button("Clear conversation"):
            st.session_state.chat = []
            st.rerun()

    if question:
        if st.session_state.asked >= MAX_QUESTIONS:
            st.warning("You've used this session's questions. Refresh the page to start over.")
            show_counter()
            return
        if daily_cap_reached():
            st.warning("The demo has hit its daily question limit. Please try again tomorrow.")
            show_counter()
            return
        st.session_state.asked += 1
        count_daily_question()
        with convo:
            with st.chat_message("user"):
                st.markdown(question)
            with st.chat_message("assistant"):
                with st.spinner("The agent is checking the data (about 20 seconds)..."):
                    try:
                        answer, tools, charts, downloads = ask_agent(question)
                    except Exception as e:  # noqa: BLE001
                        answer, tools, charts, downloads = f"Something went wrong: {e}", [], [], []
                st.markdown(answer)
                idx = len(st.session_state.chat) + 1  # index this answer will have in the history
                for j, d in enumerate(downloads):
                    download_link(d["name"], d["csv"], key=f"dl_t_{idx}_{j}")
                for j, chart in enumerate(charts):
                    draw_chart(chart, key=f"c_{idx}_{j}")
        st.session_state.chat += [{"role": "user", "content": question},
                                  {"role": "assistant", "content": answer, "tools": tools, "charts": charts,
                                   "downloads": downloads}]
    show_counter()


# ---------------------------------------------------------------------------
# Tab 2: Real domain check
# ---------------------------------------------------------------------------
def real_domain_tab() -> None:
    st.markdown(
        f"**What it does:** checks whether a real website authorizes an ad seller in its {ADS} file, "
        f"and whether that seller's {SELLERS} agrees.\n\n"
        "**How to use it:** enter a website, pick a seller, and run the check. Results come live from "
        "the public files. No passcode needed.",
        unsafe_allow_html=True)

    st.session_state.setdefault("rd_domain", "nytimes.com")
    st.session_state.setdefault("rd_ssp", "PubMatic")
    st.markdown('<div class="db-note">Try an example:</div>', unsafe_allow_html=True)
    ex_cols = st.columns(len(EXAMPLES))
    run = False
    for col, (dom, ssp) in zip(ex_cols, EXAMPLES):
        if col.button(f"{dom} + {ssp}", width="stretch"):
            st.session_state.rd_domain, st.session_state.rd_ssp = dom, ssp
            run = True

    c1, c2, c3 = st.columns([3, 2, 1.4])
    domain = c1.text_input("Website", key="rd_domain")
    ssp_name = c2.selectbox("Ad seller (SSP)", list(SSP_OPTIONS), key="rd_ssp")
    c3.markdown('<div style="height:28px"></div>', unsafe_allow_html=True)
    run = c3.button("Run check", width="stretch") or run
    if not run:
        return

    with st.spinner(f"Reading {domain}/ads.txt and {SSP_OPTIONS[ssp_name]}/sellers.json..."):
        try:
            res = call_tool("check_real_domain", {"domain": domain.strip(), "ssp_domain": SSP_OPTIONS[ssp_name]})
        except Exception as e:  # noqa: BLE001
            res = {"status": "error", "explanation": str(e)}
    if res.get("status") != "listed":
        st.warning(res.get("explanation", "No result."))
        return

    s = res.get("summary", {})
    match = s.get("consistent", 0) + s.get("consistent_other_domain", 0)
    st.markdown(f'<div class="db-status">({res["total_records"]} lines in ads.txt) '
                f'&nbsp;|&nbsp; {ssp_name}: {res["direct_count"]} DIRECT, {res["reseller_count"]} RESELLER '
                f'&nbsp;|&nbsp; sellers.json: {match} match, {s.get("type_mismatch", 0)} mismatch, '
                f'{s.get("not_listed", 0)} not listed</div>', unsafe_allow_html=True)
    if s.get("type_mismatch") or s.get("not_listed") or res.get("conflicting_ids"):
        notes = []
        if s.get("type_mismatch"):
            notes.append(f"{s['type_mismatch']} account(s) are labeled differently in the two files")
        if s.get("not_listed"):
            notes.append(f"{s['not_listed']} account(s) in ads.txt no longer exist in {ssp_name}'s sellers.json "
                         "(likely old lines nobody cleaned up)")
        if res.get("conflicting_ids"):
            notes.append(f"account(s) {', '.join(res['conflicting_ids'])} are listed as both DIRECT and RESELLER")
        st.markdown("**Worth a look:** " + "; ".join(notes) + ".")
    else:
        st.markdown("**All clear:** every account matches between the two files.")
    rows = [{"Account": l["account_id"], "ads.txt says": l["relationship"],
             "sellers.json": SELLERS_LABEL.get(l.get("sellers_json", {}).get("status"), "n/a"),
             "Registered seller": (l.get("sellers_json", {}).get("entry") or {}).get("name", "")}
            for l in res["lines"]]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
FOOTER = (
    '<div class="db-footer">'
    f'<span class="cell">Built by <a href="{SITE_URL}" target="_blank"><b>Eric Shia</b></a></span>'
    f'<span class="cell"><a href="{LINKEDIN_URL}" target="_blank">LinkedIn</a></span>'
    f'<span class="cell"><a href="{GITHUB_URL}" target="_blank">GitHub</a></span>'
    f'<span class="cell"><a href="{GITHUB_URL}#readme" target="_blank">How it works</a></span>'
    '<span class="cell grow wide">A portfolio project in Python, MCP, Streamlit and Claude</span>'
    '</div>')


def main():
    st.set_page_config(page_title="SSP Diagnostic Agent", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.markdown(FOOTER, unsafe_allow_html=True)  # pinned, so it shows while the server wakes up too
    for k, v in (("chat", []), ("unlocked", False), ("asked", 0)):
        st.session_state.setdefault(k, v)

    if not (MCP_URL and MCP_TOKEN):
        st.error("Server settings are missing. Set MCP_URL and MCP_SERVER_TOKEN.")
        st.stop()

    st.markdown('<div class="db-titlebar">SSP Diagnostic Agent<span class="cursor"></span></div>',
                unsafe_allow_html=True)
    st.write("")

    if "server_awake" not in st.session_state:
        with st.spinner("Waking the server (free hosting sleeps when idle; up to a minute)..."):
            st.session_state.server_awake = wake_server()
    if not st.session_state.server_awake:
        st.error("The server did not respond. Refresh the page to try again.")
        st.stop()

    tab1, tab2 = st.tabs(["Publisher health", "Real domain check"])
    with tab1:
        partner_health_tab()
    with tab2:
        real_domain_tab()


main()
