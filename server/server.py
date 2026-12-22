"""SSP Diagnostic Agent: MCP server.

Tools for a fictional SSP (Exchange Z): ads.txt / sellers.json authorization
checks and deal health diagnostics on synthetic data. Real publisher domains can
also be checked live (authorization only, never paired with invented numbers).

Local:  python server/server.py            (stdio, for Claude Desktop)
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.mcpserver import MCPServer  # noqa: E402

from server import adstxt, diagnostics as dx  # noqa: E402

SSP = dx.ssp_info()

mcp = MCPServer(
    name="ssp-diagnostic-agent",
    instructions=(
        f"Diagnostic tools for {SSP['name']} ({SSP['domain']}), a fictional SSP with synthetic data "
        f"as of {SSP['as_of_date']}. Treat that date as today. To explain a revenue drop, follow the "
        "revenue_diagnostic prompt: market check, authorization, traffic, bid funnel, change log, then "
        "rank causes with evidence. Cite numbers from tool results; never invent them. Real domains "
        "(not .example) can be checked for ads.txt authorization only."
    ),
)


def _pub_ref(publisher: str) -> dict:
    return dx.resolve_publisher(publisher)


# ---------------------------------------------------------------------------
# Roster
# ---------------------------------------------------------------------------
@mcp.tool()
def list_publishers() -> dict:
    """List every publisher on Exchange Z with its domain, account ID, expected ads.txt
    relationship and vertical. Use this to find a publisher's ID or exact name."""
    return {"ssp": SSP, "publishers": [
        {k: p[k] for k in ("publisher_id", "name", "domain", "vertical",
                           "seller_account_id", "ads_txt_relationship")} for p in dx.roster()]}


@mcp.resource("ssp://roster", name="Publisher roster", mime_type="application/json",
              description="Exchange Z's publisher roster: domains, account IDs, expected ads.txt relationship.")
def roster_resource() -> str:
    return json.dumps(list_publishers(), indent=2)


# ---------------------------------------------------------------------------
# Authorization
# ---------------------------------------------------------------------------
@mcp.tool()
def check_authorization(publisher: str) -> dict:
    """Check one Exchange Z publisher's authorization: is Exchange Z listed in its ads.txt
    with the right account ID and relationship, and does Exchange Z's sellers.json agree?
    Accepts a publisher ID (P02), name or domain. Statuses: pass, missing, wrong_account_id,
    label_conflict, reseller_only, sellers_json_type_mismatch, ads_txt_unavailable."""
    p = _pub_ref(publisher)
    res = adstxt.check_publisher(p["domain"], SSP["domain"], p["seller_account_id"],
                                 p["ads_txt_relationship"])
    res["publisher"] = f"{p['publisher_id']} {p['name']}"
    return res


@mcp.tool()
def check_roster() -> dict:
    """Weekly authorization sweep: run the authorization check on every publisher and
    group the results. Use for 'did any publisher drop our line?' questions."""
    from concurrent.futures import ThreadPoolExecutor

    adstxt.fetch_sellers_json(SSP["domain"])  # warm the cache once for every check below

    def one(p):
        r = adstxt.check_publisher(p["domain"], SSP["domain"], p["seller_account_id"],
                                   p["ads_txt_relationship"])
        return {"publisher": f"{p['publisher_id']} {p['name']}", "domain": p["domain"],
                "status": r["status"], "explanation": r.get("explanation")}

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(one, dx.roster()))
    issues = [r for r in results if r["status"] not in ("pass", "reseller_only")]
    return {
        "checked": len(results),
        "passing": sum(r["status"] == "pass" for r in results),
        "informational": [r for r in results if r["status"] == "reseller_only"],
        "issues": issues,
    }


@mcp.tool()
def check_real_domain(domain: str, ssp_domain: str) -> dict:
    """Live check on a REAL publisher website: list every line for an SSP in the
    publisher's ads.txt and look each account up in that SSP's sellers.json.
    Examples: domain='cnn.com', ssp_domain='indexexchange.com'. Magnite appears in
    ads.txt as rubiconproject.com. Returns authorization facts only, no revenue data."""
    res = adstxt.lines_for_ssp(domain, ssp_domain)
    if "lines" in res and len(res["lines"]) > 40:
        res["lines_shown"] = 40
        res["lines"] = res["lines"][:40]
    return res


# ---------------------------------------------------------------------------
# Deal health diagnostics
# ---------------------------------------------------------------------------
@mcp.tool()
def get_revenue_trend(publisher: str, days: int = 30) -> dict:
    """Daily and weekly revenue for the last N days, with change vs the prior N days."""
    return dx.revenue_trend(publisher, days)


@mcp.tool()
def find_revenue_shifts(publisher: str) -> dict:
    """Find the dates where a publisher's revenue diverged from the market (seasonality
    removed). Start here to pin down WHEN a drop happened. No shifts = market-wide."""
    return dx.find_revenue_shifts(publisher)


@mcp.tool()
def get_exchange_overview(days: int = 30) -> dict:
    """Exchange-wide totals across every publisher: daily revenue for the last N days, plus
    revenue, ad requests, fill rate and eCPM for the last 7 days vs the prior 7.
    Use for 'how is the exchange doing'."""
    return dx.exchange_overview(days)


@mcp.tool()
def get_portfolio_trends(days: int = 30) -> dict:
    """Revenue trends across ALL publishers in one call: each one's average daily revenue for
    the last N days vs the prior N days, its gap vs the market median, and the dates in either
    window where it split from the market. Use for 'which partners are up or down' questions."""
    return dx.portfolio_trends(days)


@mcp.tool()
def compare_to_market(publisher: str, around_date: str | None = None, days: int = 7) -> dict:
    """Compare a publisher's revenue change with the other publishers over the same
    windows (the 7 days before vs after around_date, or the latest 7 vs prior 7).
    Rules out seasonality and market-wide demand changes."""
    return dx.compare_to_market(publisher, around_date, days)


@mcp.tool()
def get_traffic_trend(publisher: str, days: int = 30) -> dict:
    """Page views and ad requests for the last N days. A traffic drop shows up here."""
    return dx.traffic_trend(publisher, days)


@mcp.tool()
def get_bid_funnel(publisher: str, around_date: str | None = None, days: int = 7,
                   by: str = "dsp") -> dict:
    """Before/after bid funnel (requests sent, bids, wins, impressions, revenue, bid rate,
    win rate, eCPM) around a date, split by='dsp' or by='deal'. The best tool for telling
    traffic, authorization, floor, QPS, block and deal problems apart."""
    return dx.bid_funnel(publisher, around_date, days, by)


@mcp.tool()
def get_change_log(publisher: str, days: int = 60) -> dict:
    """Floor changes, QPS limits, blocks and deal status changes for a publisher,
    plus its PMP deals with start and end dates."""
    return dx.change_log(publisher, days)


@mcp.tool()
def draft_fix_message(publisher: str, issue: str) -> dict:
    """Draft the fix for an authorization problem. issue: 'missing' or 'wrong_account_id'
    (email to the publisher with the exact ads.txt line) or 'sellers_json_mismatch'
    (internal ticket for Exchange Z supply ops)."""
    return dx.draft_fix_message(publisher, issue)


# ---------------------------------------------------------------------------
# Prompts (saved workflows)
# ---------------------------------------------------------------------------
@mcp.prompt(title="Revenue diagnostic",
            description="Find out why a publisher's revenue dropped, with ranked causes and evidence.")
def revenue_diagnostic(publisher: str) -> str:
    return f"""You are helping an Exchange Z account manager explain a revenue change for {publisher}.
Work through these steps with the tools, in order:

1. find_revenue_shifts: when did revenue diverge from the market? If there are no shifts,
   confirm with compare_to_market and explain it as market-wide (seasonality), then stop.
2. compare_to_market around each shift date: how far below the market?
3. check_authorization: is our ads.txt line present and correct, and does sellers.json agree?
4. get_traffic_trend: did page views or ad requests fall?
5. get_bid_funnel around each shift date, by='dsp' (and by='deal' if the publisher has deals).
6. get_change_log: any floor, QPS, block or deal change on or near those dates?

Then answer for a non-technical account manager:
- One-line answer first.
- Ranked likely causes, each with the specific numbers that support it and the date.
- What rules out the other common causes (traffic, authorization, floor, QPS, block, deal, seasonality).
- Recommended next step. If it is an authorization problem, offer to draft the fix with draft_fix_message.
Keep it short and plain. Only cite numbers that came from the tools."""


@mcp.prompt(title="Weekly authorization sweep",
            description="Check every publisher's ads.txt and sellers.json setup and list what needs fixing.")
def weekly_authorization_sweep() -> str:
    return """Run check_roster. Summarize for Exchange Z supply ops:
- How many publishers passed.
- Each issue: publisher, what is wrong, and who fixes it (publisher for ads.txt, us for sellers.json).
- Informational items (reseller paths) separately.
Then offer to draft the fix messages with draft_fix_message."""


if __name__ == "__main__":
    mcp.run()  # stdio transport for local Claude Desktop testing
