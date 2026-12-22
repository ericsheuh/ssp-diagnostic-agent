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

Status: Phase 6 (Streamlit front end) in progress.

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

## Accuracy

Each of the 15 publishers has a planted root cause (or none) recorded in
`data/answer_key.json`. `evals/run_evals.py` has Claude run the Revenue diagnostic on
every publisher using the real MCP tools, then scores its verdict against the key.

**Latest run (claude-sonnet-5-5): 15/15 correct**
- 10/10 planted problems diagnosed correctly, including the compound case (traffic drop + floor raise two days apart)
- 5/5 clean publishers with no false alarm
- 5.8 tool calls per diagnosis on average; clean publishers resolve in 2 to 4 calls

Full table: [evals/results.md](evals/results.md)

```bash
python evals/run_evals.py              # needs ANTHROPIC_API_KEY in .env
python evals/run_evals.py --only P08   # one publisher
```

## Hosted server (Render)

`server/http_app.py` serves the same tools over Streamable HTTP at `/mcp`, behind a bearer
token (`MCP_SERVER_TOKEN`). `/health` is open for uptime checks. `render.yaml` defines the
service; Render generates the token.

```bash
# local test of the hosted version
MCP_SERVER_TOKEN=dev-token uvicorn server.http_app:app --port 8000
MCP_URL=http://127.0.0.1:8000 MCP_SERVER_TOKEN=dev-token python tests/test_http_server.py

# after deploying: Claude API -> hosted server, end to end
python tests/test_connector.py
```

## Streamlit app

`app/streamlit_app.py` (Winamp theme), two tabs:

- **Partner health:** every partner's ads.txt / sellers.json status in plain English (read
  directly from the hosted MCP server's `check_roster` tool, no AI), next to an AI agent chat with
  preset prompts ("Why did this partner's revenue drop?", "Which partners need a fix this week?").
  The agent calls the same MCP server through the Claude API's MCP connector. Live questions need a
  passcode; visitors without one see a saved example.
- **Real domain check:** a live check of any real website's ads.txt against an SSP's sellers.json.

```bash
streamlit run app/streamlit_app.py   # reads MCP_URL, MCP_SERVER_TOKEN, ANTHROPIC_API_KEY, APP_PASSCODE
```
