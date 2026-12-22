# SSP Diagnostic Agent: notes for Claude Code

Portfolio project by Eric Shia (ad tech PM). An MCP server plus a Streamlit app that diagnoses why an SSP
publisher's revenue changed. Read README.md for the overview.

## Rules (always)

- Synthetic data only. Never use data, schemas or metric names from any current or past employer.
- Real publisher domains are used only for the live ads.txt / sellers.json check, never paired with invented performance data.
- Never ask for or print API keys or tokens. Keys live in `.env` locally and in host secrets when deployed.
- UI text is plain: no emojis on buttons, labels or headings.
- Don't push UI changes before Eric previews them locally (`./run_local.sh`). Don't send screenshots unless he asks.
- Answers' tables and charts are built from tool results in code (`app/tables.py`), never typed by the model.
- Wording in the UI: "publisher" (not "partner"). Rounding: whole-number percentages, one decimal under 1%.

## Where things are

- `server/diagnostics.py`: all data access (the only file that changes for a real company's data)
- `server/server.py`: the 13 MCP tools and 2 saved prompts; `server/http_app.py`: hosted wrapper with bearer auth
- `server/adstxt.py`: ads.txt / sellers.json fetch, parse and checks (mock files come from GitHub raw)
- `app/streamlit_app.py`: the app; `app/prompts.py`: the agent's system prompt; `app/tables.py`: marker lines -> tables, charts, CSVs
- `data/generate_data.py`: synthetic data (story calendar shifted by `SHIFT_WEEKS`; numbers stay identical)
- `evals/run_evals.py`: scores the agent against `data/answer_key.json` (`--app` uses the app's prompt)
- `docs/ROLLOUT_PLAN.md`, `docs/DEMO_SCRIPT.md`

## Run and test

```bash
source .venv/bin/activate
./run_local.sh                               # local server + app at localhost:8501
python tests/test_mcp_server.py              # all tools over stdio
MOCK_SOURCE=local python tests/test_adstxt.py
python evals/run_evals.py --app              # costs about $1-2 in API usage; last run 15/15
```

## Deploy

Push to `main` on GitHub (ericsheuh/ssp-diagnostic-agent). Render redeploys the server and Streamlit Cloud redeploys
the app. Server changes need Render to finish before the app works against them.

## Gotchas

- Bump `CHART_VERSION` in the app when chart data changes shape (charts are cached for 15 minutes).
- The Render free tier sleeps; the first load can take up to a minute.
- When the app runs against an older server, the overview shows a warning with error details.
