# SSP Diagnostic Agent

**Live demo:** [ssp-diagnostic-agent.streamlit.app](https://ssp-diagnostic-agent.streamlit.app/) · built by [Eric Shia](https://www.linkedin.com/in/ericshia/)

An AI agent that answers the question every SSP supply team gets asked: **"Why did this publisher's revenue drop?"**

It checks each publisher's ads.txt and sellers.json setup, compares the publisher with the rest of the market, walks the bid funnel and the change log, and gives a short answer: the cause, the evidence, what it ruled out, and the fix. Under the hood it's an **MCP server** with 13 tools, used by Claude.

All publisher data is **synthetic**: 15 fictional publishers on a fictional exchange ("Exchange Z"), each given one hidden problem or none. The Real domain check tab uses real, live websites.

## The problem

When a publisher's revenue drops, someone in ad ops opens five dashboards and starts guessing. Was it traffic? A price floor? A buyer that stopped bidding? A deal that ended? Or did the publisher break their ads.txt file, so buyers no longer trust the inventory? Most of the time it's one of about seven causes, and checking them is slow and repetitive. That's a good job for an agent.

**Who it's for:** SSP supply and ad ops teams, account managers, and publisher-facing support.

## What's in the app

| Area | What it does | AI? |
|---|---|---|
| Exchange overview | Revenue, ad requests, fill rate, eCPM and setup problems; a revenue chart with filters; red lines mark the days a publisher split from the market, with the logged change on hover | No, straight from the data |
| Publishers table | Every publisher's ads.txt / sellers.json status, with a glossary of how to fix each one | No |
| AI agent | Preset prompts or free chat: troubleshoot a publisher, 30-day trends, a 7-day report, a revenue chart | Yes (passcode-gated to keep costs down) |
| Real domain check | Any real website's ads.txt checked against a real SSP's sellers.json, live | No |
| "Could this run on your company's data?" | How it would deploy at a real exchange, plus a [4-week rollout plan](docs/ROLLOUT_PLAN.md) | No |

## How it works

```
Streamlit app  ->  Claude (Anthropic API)  ->  MCP server on Render (13 tools)  ->  synthetic SSP database
                                                                                 ->  live ads.txt / sellers.json files
```

The agent investigates in a fixed order: when did revenue change, did the publisher split from the market, is the ads.txt setup right, did traffic fall, which buyers stopped bidding, what changed in the log. Then it answers in a set shape: one bold line, a before/after table, the cause, what it ruled out, and the next step.

| Tool | What it answers |
|---|---|
| `check_authorization` / `check_roster` | Is Exchange Z listed correctly in ads.txt, and does sellers.json agree? |
| `check_real_domain` | The same check on any real website |
| `find_revenue_shifts` | On which days did this publisher split from the market? (seasonality removed) |
| `compare_to_market` | Is the drop publisher-specific or market-wide? |
| `get_bid_funnel` | Requests, bids, wins and revenue before and after, by buyer or deal |
| `get_traffic_trend`, `get_revenue_trend` | Traffic and revenue over time |
| `get_change_log` | Floor changes, buyer limits, blocks, deal changes |
| `get_portfolio_trends`, `get_exchange_overview` | Every publisher at once; exchange-wide totals |
| `list_publishers`, `draft_fix_message` | The roster; a ready-to-send fix email or ticket |

## Design choices worth calling out

- **Numbers come from the data, not the model.** Claude decides *which* table or chart belongs in an answer and writes a short marker line; the app builds the table from the tool results. That rules out copy errors in figures. Full-precision CSVs can be downloaded under every table and chart.
- **"Ruled out" is part of every answer.** Saying what was checked and eliminated is what makes a diagnosis trustworthy.
- **Accuracy is measured, not assumed.** Each publisher has a planted cause in `data/answer_key.json`, and the evals score the agent against it using the same prompt visitors get.
- **Synthetic data only.** Nothing from any employer, past or present. Real websites are used only for the live authorization check and never paired with invented performance numbers.
- **Cheap to run.** Passcode on live answers, per-session and daily question caps, and a free-tier server.

## Results

**Latest eval run, using the app's exact prompt (claude-sonnet-5-5): 15/15 correct**
- 10/10 planted problems diagnosed, including a compound case (traffic drop and a price floor raise two days apart)
- 5/5 healthy publishers with no false alarm
- About 8 tool calls and 10 seconds per diagnosis

Full table: [evals/results_app.md](evals/results_app.md)

## Running it at a real company

Only the data connection changes: swap the synthetic database for read-only queries on the exchange's reporting tables, point the checks at its SSP domain, and choose where the team asks (Slack, Claude Desktop, or a page like this one). See the [rollout plan](docs/ROLLOUT_PLAN.md).

---

## For developers

**Setup (macOS, Python 3.12):**
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then add your own keys; never commit .env
```

**Preview everything locally** (local MCP server + app, no Render): `./run_local.sh`

**Tests and evals:**
```bash
python tests/test_mcp_server.py           # every tool over stdio, like Claude Desktop
MOCK_SOURCE=local python tests/test_adstxt.py
python tests/check_real_domain.py         # live check on real publishers
python evals/run_evals.py --app           # score the agent (needs ANTHROPIC_API_KEY)
```

**Data:** `python data/generate_data.py` rebuilds `data/ssp.db` and the answer key. Dates are shifted forward by `SHIFT_WEEKS` so the data looks recent; every number stays the same.

**Layout:**
```
server/      MCP server: tools (server.py), data access (diagnostics.py), ads.txt checks (adstxt.py), hosted wrapper (http_app.py)
app/         Streamlit app, agent prompt (prompts.py), tables and charts built from data (tables.py)
data/        synthetic data generator, database, answer key
mock_files/  ads.txt files for the fictional publishers and Exchange Z's sellers.json
evals/       accuracy scoring against the answer key
docs/        rollout plan, demo script
```

**Hosting:** the MCP server runs on Render (`render.yaml`, bearer-token auth, open `/health` endpoint). The app runs on Streamlit Community Cloud, with keys in its secrets settings.
