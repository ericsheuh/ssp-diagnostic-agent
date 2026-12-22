# Rolling out the SSP Diagnostic Agent at your company

**What it does:** it tells ad ops and supply teams *why* a publisher's revenue changed, and checks every publisher's ads.txt and sellers.json setup. The demo runs on synthetic data for a fictional exchange. This plan covers moving it to real data.

**The short version:** only the data connection changes. The agent's instructions, its tools, the answer format and the evals carry over as they are. A realistic rollout takes about **4 weeks**, mostly data mapping and security review.

## How it connects

```
Your data warehouse  ->  MCP server (13 tools)  ->  Claude  ->  Slack / Claude Desktop / web app
     changes               stays the same          stays the same      you choose
```

| Part | At your company |
|---|---|
| Data | Read-only queries on your reporting tables replace the synthetic SQLite database. All data access lives in one file (`server/diagnostics.py`). |
| ads.txt / sellers.json checks | Point them at your SSP domain. They already run on live sites today. |
| MCP server and tools | No change. |
| Agent instructions and answer format | No change. Tables and charts in answers are still built from the data, never typed by the model. |
| Where people use it | Slack, Claude Desktop, or a hosted page like the demo. |

## Four-week plan

| Week | Goal | Work | Done when |
|---|---|---|---|
| 1 | Connect the data | Read-only service account. Map your tables to the data the tools need: daily revenue by publisher, buyer and deal; ad requests and page views; bids, wins and impressions; the change log (floors, QPS limits, blocks, deals). | Every tool returns real numbers for 3 test publishers. |
| 2 | Point the checks and validate | Set your SSP domain and sellers.json. Replay 5 to 10 past revenue incidents and score the agent with the existing evals. | The agent names the right cause on at least 80% of past incidents. |
| 3 | Put it where the team works | Slack command or Claude Desktop setup for ad ops; a daily ads.txt and sellers.json sweep posted to an alerts channel. | A pilot group can ask questions without help. |
| 4 | Pilot and measure | Two weeks of real use by a small ad ops group; collect wrong answers and feed them back into the evals. | Metrics below reviewed with the team. |

## What I'd need from you

- Read access to the reporting tables (or a sample export to start)
- Your SSP domain and sellers.json URL
- A security review contact
- 5 to 10 past revenue incidents with known causes, to test against
- 2 or 3 ad ops people for the pilot

## How we'd measure success

- **Time to diagnosis:** hours of manual digging down to minutes
- **Accuracy:** share of past and live incidents where the agent names the right cause
- **Setup problems caught early:** ads.txt and sellers.json issues found by the daily sweep before buyers stop bidding
- **Adoption:** weekly active users in ad ops and supply teams

## Risks and how they're handled

| Risk | Mitigation |
|---|---|
| Data access and security | Read-only access, no user-level data, keys stored in a secrets manager, never in code or chat. |
| Wrong answers | Every answer shows what was ruled out; tables come straight from the data; evals rerun on every change. |
| Cost | A question cap per user and per day; model choice tuned to the job. |
| Your schema differs from the demo | Each tool needs one query, so the mapping stays small and contained in one file. |

## Out of scope for the first version

- Making changes automatically (for example, lowering a price floor). The agent recommends and drafts; people act.
- Forecasting future revenue.
