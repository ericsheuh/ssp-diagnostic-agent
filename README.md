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

Status: Phase 1 (synthetic SSP database) complete.

## Synthetic data

```bash
python data/generate_data.py   # rebuilds data/ssp.db and data/answer_key.json
python data/plot_scenarios.py  # data/scenario_check.png for a visual check
```
