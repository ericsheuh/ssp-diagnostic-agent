# SSP Diagnostic Agent: Project Plan

## Summary

An MCP server that helps SSP teams answer "Why did this publisher's revenue drop?" It runs an authorization check (ads.txt and sellers.json) and deal health diagnostics on a synthetic SSP database, and Claude ranks the likely causes with evidence. A Streamlit front end (Winamp theme) lets anyone try it from a hosted link.

- **Primary user:** SSP account managers (publisher success): frequent, urgent revenue questions, no direct SQL access
- **Secondary user:** SSP supply ops: roster-wide authorization sweeps
- **Version 1:** authorization check (ads.txt + sellers.json), including live checks on real domains
- **Version 2:** full revenue diagnostic on a fictional SSP, with authorization as one layer

## Project rules

- Synthetic data only. Nothing from a current or past employer: no real data, schemas, internal metric names or tools.
- Real publisher domains are used only for the live authorization check, never paired with invented performance data.
- Never ask for the API key in chat. Keys live in `.env` locally and in host secrets when deployed.
- UI text stays plain: no emojis on buttons, labels or headings.
- Same patterns as the other two agents: human-readable output, passcode gate for live Claude calls (visitors request it on LinkedIn).

## Architecture

```
Visitor -> Streamlit app (Winamp theme, passcode)
        -> Claude API (MCP connector, beta)
        -> MCP server on Render (Streamable HTTP, token-protected)
             -> SQLite synthetic SSP database
             -> ads.txt / sellers.json over the web
                (mock files on GitHub, or real domains)
```

Local development: the same server runs over stdio in Claude Desktop for testing.

## Stack

Python 3.11+, official MCP Python SDK, SQLite, httpx, pandas, Streamlit, Anthropic Python SDK, GitHub, Render (server), Streamlit Community Cloud (front end), GitHub (mock files).

## Repo layout

```
ssp-diagnostic-agent/
  PROJECT_PLAN.md
  README.md
  data/
    generate_data.py      # seeded synthetic SSP generator
    ssp.db                # generated output
    answer_key.json       # planted cause per publisher
  mock_files/
    pubs/<publisher>/ads.txt
    sellers.json
  server/
    server.py             # MCP server: tools, resources, prompts
    adstxt.py             # fetch + parse ads.txt / sellers.json
    diagnostics.py        # SQL-backed diagnostic queries
  evals/
    run_evals.py          # scores Claude against answer_key.json
  app/
    streamlit_app.py      # Winamp-themed front end
  .env.example
  requirements.txt
```

## Phase 0: Setup

- Project folder, Python virtual environment, `requirements.txt`, `.env.example`, `.gitignore`
- Public GitHub repo: `ericsheuh/ssp-diagnostic-agent`
- **Done when:** a hello-world MCP server shows up in Claude Desktop

## Phase 1: Synthetic SSP database

Fictional SSP ("Exchange Z") with ~15 fictional publishers and 90 days of daily data.

| Table | Fields |
|---|---|
| `publishers` | publisher_id, name, domain, seller_account_id, relationship (DIRECT/RESELLER), vertical |
| `deals` | deal_id, publisher_id, dsp, floor_cpm, start_date, end_date, status |
| `daily_supply` | date, publisher_id, page_views, ad_requests |
| `bid_funnel` | date, publisher_id, dsp, requests_sent, bids, wins, impressions, revenue |
| `change_log` | date, publisher_id, change_type (floor, deal_status, qps_limit, block), detail |

Baseline: weekday patterns, a Q4 lift, a post-peak softening, random noise (fixed seed). Dates end Dec 21, 2026 (generate_data.py SHIFT_WEEKS).

Planted scenarios (one per publisher, plus controls):

| # | Cause | Signature in the data |
|---|---|---|
| 1 | Traffic drop | Ad requests fall; bid and win rates steady |
| 2 | ads.txt line removed | Requests steady; bids from every DSP drop the same day; ads.txt check fails |
| 3 | Floor raised | Bids steady; win rate drops; floor change logged that day |
| 4 | QPS throttle | One DSP's requests flatten at a cap; other DSPs normal |
| 5 | Deal expired or paused | One deal's impressions go to zero on its end date |
| 6 | Seasonality | All publishers soften after the seasonal peak; no publisher-specific change |
| 7 | Buyer block | One DSP's wins drop; block logged |
| 8 | Compound | Traffic drop and floor change in the same week |
| 9 | sellers.json mismatch | DIRECT in ads.txt, INTERMEDIARY in sellers.json |
| - | Healthy controls | No issue; the tool should say so |

- **Done when:** `ssp.db` and `answer_key.json` are generated, and charts confirm each signature is visible

## Phase 2: Authorization files

- Mock ads.txt per fictional publisher (pass, missing line, wrong account ID, label conflict, reseller-only), with realistic formatting quirks (comments, spacing, casing)
- Mock sellers.json for Exchange Z
- Hosted in this repo and fetched over the web from GitHub (raw.githubusercontent.com), so no change to the personal site is needed
- Parser handles redirects, timeouts, missing files, comments, casing and subdomains
- Real-domain mode: check any live domain against any SSP's public sellers.json
- **Done when:** parser returns correct results for every mock case and at least 3 real domains

## Phase 3: MCP server

Tools:

| Tool | Returns |
|---|---|
| `check_ads_txt(domain, ssp_domain, account_id)` | Status (pass, missing, wrong ID, label conflict, reseller-only), matched line, explanation |
| `check_sellers_json(account_id)` | Seller entry, type, consistency with ads.txt |
| `check_roster()` | Authorization results for every publisher on the roster |
| `get_revenue_trend(publisher, days)` | Daily revenue, change vs prior period |
| `get_traffic_trend(publisher, days)` | Page views and ad requests |
| `get_bid_funnel(publisher, days, by)` | Requests, bids, wins, impressions by DSP or deal |
| `get_change_log(publisher, days)` | Floor, deal, QPS and block changes |
| `compare_to_market(publisher, days)` | Publisher change vs all-publisher change |
| `draft_fix_message(publisher, issue)` | Plain-language note to the publisher or internal ticket text |

- Resource: publisher roster
- Prompts: "Revenue diagnostic" (market, authorization, traffic, bid funnel, change log, then ranked causes with evidence) and "Weekly authorization sweep"
- Tools return raw numbers; Claude shows evidence for every conclusion
- **Done when:** both prompts work end to end in Claude Desktop

## Phase 4: Accuracy testing

- Script runs the diagnostic for every scenario through the Claude API and compares against the answer key
- Track correct-cause rate, false alarms on healthy controls, compound-case handling
- Tune tool outputs and prompt until results are stable
- **Done when:** results table recorded in README (target: all single-cause scenarios correct, no false alarms)

## Phase 5: Host the server (Render)

- Switch to Streamable HTTP transport, add bearer token check
- Deploy from GitHub; database ships with the repo
- **Done when:** the Claude API MCP connector can call the hosted server with the token

## Phase 6: Streamlit front end (Winamp theme)

- Passcode gate for live Claude calls, consistent with the other two agents
- Preset buttons: Run weekly sweep, Check one publisher, Why did revenue drop?, Check a real domain
- Chat box for free-form questions
- Results panel: ranked causes, evidence, charts, drafted fix message
- Deploy on Streamlit Community Cloud
- **Done when:** a visitor can run every preset from the hosted link

## Phase 7: Demo and polish

- README: problem, users, architecture, how to plug in real data, eval results
- Demo script: Version 1 on a real domain, then Version 2 diagnostic on Exchange Z
- Add to ericshia.com
- **Done when:** demo runs cleanly start to finish in under 5 minutes

## Interview talking points

- The lookup is the easy part; the product is check, diagnose, fix, confirm
- Authorization is checked early: fast, and it rules out a whole category of causes
- Accuracy is measured against planted ground truth, not assumed
- Real-world rollout: connect read-only to the SSP's reporting database and change log, point at its sellers.json and roster, map field names, tune thresholds, backtest on solved incidents, pilot with one team
