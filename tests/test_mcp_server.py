"""Calls every MCP tool over stdio, the same way Claude Desktop does.

Run: python tests/test_mcp_server.py
"""

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = Path(__file__).resolve().parent.parent / "server" / "server.py"

CALLS = [
    ("list_publishers", {}),
    ("check_roster", {}),
    ("check_authorization", {"publisher": "Velocity Auto"}),
    ("find_revenue_shifts", {"publisher": "P08"}),
    ("compare_to_market", {"publisher": "P06", "around_date": "2026-12-10"}),
    ("get_revenue_trend", {"publisher": "P02", "days": 14}),
    ("get_traffic_trend", {"publisher": "riverton", "days": 30}),
    ("get_bid_funnel", {"publisher": "P04", "around_date": "2026-11-19"}),
    ("get_bid_funnel", {"publisher": "P05", "around_date": "2026-11-23", "by": "deal"}),
    ("get_change_log", {"publisher": "P07"}),
    ("get_portfolio_trends", {"days": 30}),
    ("get_exchange_overview", {"days": 30}),
    ("draft_fix_message", {"publisher": "P02", "issue": "missing"}),
]


def brief(name: str, data: dict) -> str:
    if name == "list_publishers":
        return f"{len(data['publishers'])} publishers"
    if name == "check_roster":
        return f"{data['passing']} pass; issues: " + ", ".join(f"{i['publisher']}={i['status']}" for i in data["issues"])
    if name == "check_authorization":
        return f"{data['status']}: {data['explanation'][:110]}"
    if name == "find_revenue_shifts":
        return str(data["publisher_specific_shifts"])
    if name == "compare_to_market":
        return f"pub {data['publisher_revenue_change_pct']}% vs market {data['market_median_change_pct']}%: {data['interpretation']}"
    if name == "get_revenue_trend":
        return f"total {data['total_revenue']} vs prior {data['prior_period_revenue']} ({data['change_vs_prior_pct']}%)"
    if name == "get_traffic_trend":
        return f"weekly page views: {list(data['avg_daily_page_views_by_week'].values())}"
    if name == "get_bid_funnel":
        return "; ".join(f"{g}: rev {v['change_pct']['avg_daily_revenue']}% req {v['change_pct']['avg_daily_requests_sent']}%"
                         for g, v in data["groups"].items() if v["change_pct"])
    if name == "get_change_log":
        return str([c["detail"] for c in data["changes"]])
    if name == "get_portfolio_trends":
        return f"market {data['market_median_change_pct']}%; most below: " + ", ".join(
            f"{p['publisher_id']} {p['change_pct']}%" for p in data["publishers"][:3])
    if name == "draft_fix_message":
        return f"{data['subject']} | line: {data['exact_line']}"
    return json.dumps(data)[:150]


async def main() -> int:
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    failures = 0
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = [t.name for t in (await s.list_tools()).tools]
            prompts = [p.name for p in (await s.list_prompts()).prompts]
            resources = [str(x.uri) for x in (await s.list_resources()).resources]
            print(f"tools ({len(tools)}): {', '.join(tools)}")
            print(f"prompts: {prompts}   resources: {resources}\n")
            for name, args in CALLS:
                res = await s.call_tool(name, args)
                if res.is_error:
                    failures += 1
                    print(f"[FAIL] {name} {args}: {res.content[0].text[:200]}")
                    continue
                data = res.structured_content or json.loads(res.content[0].text)
                data = data.get("result", data) if isinstance(data, dict) else data
                print(f"[ OK ] {name} {args}\n       {brief(name, data)}")
            pr = await s.get_prompt("revenue_diagnostic", {"publisher": "Summit Trail Weekly"})
            print(f"\n[ OK ] prompt revenue_diagnostic: {len(pr.messages[0].content.text)} chars")
    print(f"\n{'All tool calls succeeded' if not failures else f'{failures} failure(s)'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
