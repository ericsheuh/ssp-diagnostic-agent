# SSP Diagnostic Agent

An MCP server that helps SSP teams answer "Why did this publisher's revenue drop?"
It checks ads.txt and sellers.json authorization and runs deal health diagnostics
on a synthetic SSP database. Claude ranks the likely causes with evidence.

All data is synthetic. See PROJECT_PLAN.md for the full plan.

## Local setup (macOS)

```bash
cd ~/Documents/ssp-diagnostic-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Status: Phase 3 (MCP server tools) complete.

## Synthetic data

```bash
python data/generate_data.py   # rebuilds data/ssp.db and data/answer_key.json
python data/plot_scenarios.py  # data/scenario_check.png for a visual check
```

## Authorization files

Mock ads.txt files for each fictional publisher and Exchange Z's sellers.json live in
`mock_files/`. The checker fetches them from this repo on GitHub, the same way it fetches
a real publisher's file from the web. Real domains are checked live.

```bash
python mock_files/build_mock_files.py      # rebuild the mock files
MOCK_SOURCE=local python tests/test_adstxt.py   # offline test of every mock case
python tests/test_adstxt.py                # same test, fetching from GitHub
python tests/check_real_domain.py          # live check on real publishers
```

## MCP server

`server/server.py` exposes 11 tools, a roster resource and 2 saved prompts.

| Tool | What it answers |
|---|---|
| `list_publishers` | Who is on the roster? |
| `check_authorization` | Is our ads.txt line right, and does sellers.json agree? |
| `check_roster` | Weekly sweep: which publishers have authorization problems? |
| `check_real_domain` | Live ads.txt + sellers.json check on a real website |
| `find_revenue_shifts` | When did this publisher diverge from the market? |
| `compare_to_market` | Is the drop publisher-specific or market-wide? |
| `get_revenue_trend` | Daily and weekly revenue |
| `get_traffic_trend` | Page views and ad requests |
| `get_bid_funnel` | Before/after funnel by DSP or deal |
| `get_change_log` | Floor, QPS, block and deal changes |
| `draft_fix_message` | Publisher email or internal ticket for authorization fixes |

Prompts: **Revenue diagnostic** (step-by-step investigation) and **Weekly authorization sweep**.

```bash
python tests/test_mcp_server.py   # calls every tool over stdio, like Claude Desktop
```
