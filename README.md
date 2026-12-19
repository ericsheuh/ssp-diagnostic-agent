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

Status: Phase 2 (authorization files and parser) complete.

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
