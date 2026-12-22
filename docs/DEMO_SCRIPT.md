# Demo script (under 5 minutes)

Before you start: open the app, unlock the agent, and let the page load once (the free server can take a minute to wake up).

## 1. The problem (30 seconds)

- When a publisher's revenue drops, someone in ad ops opens five dashboards and starts guessing.
- It's usually one of about seven causes: traffic, price floor, a capped or blocked buyer, an expired deal, a broken ads.txt, or just the season.
- I built an agent that checks all of them and tells you which one it is.
- Everything here is synthetic: 15 fake publishers, each with one hidden problem or none.

## 2. The overview (45 seconds)

- Top cards: revenue's down about 15% this week, but ad requests are flat.
- Fill rate is what dropped. So traffic's fine, buyers just stopped buying.
- Setup problems: 3 of 15 publishers have an ads.txt or sellers.json issue.
- Pick Coastline Travel in the chart. Two red lines: the days it split from the market.
- Hover the second one: "Open-auction floor changed from $2.00 to $4.00." That's from the change log, not the AI.

## 3. Ask the agent (90 seconds)

- Click "Troubleshoot Velocity Auto."
- While it runs: it's checking the shift date, the market, ads.txt, traffic, buyers and the change log, in that order.
- The answer: revenue fell 85%, requests flat, bids collapsed across every buyer.
- Cause: ads.txt lists Exchange Z with the wrong account ID, so buyers can't verify the inventory.
- "Ruled out" shows what it checked and eliminated. That's what makes it trustworthy.
- The table under it is built from the data, not typed by the model. You can download the exact numbers.

## 4. A real website (45 seconds)

- Real domain check tab: pick nytimes.com and PubMatic, run it.
- This reads their live ads.txt and PubMatic's live sellers.json.
- It flags things like stale lines and accounts listed as both DIRECT and RESELLER, the stuff that quietly costs publishers bids.

## 5. Why it's built this way (60 seconds)

- It's an MCP server: 13 tools any AI client can use. Claude Desktop, this app, or a Slack bot.
- I measured accuracy against the planted answers: 15 out of 15, no false alarms on the healthy publishers.
- To run it at a real exchange, only the data connection changes. "Could this run on your company's data?" has the 4-week plan.

## If they ask

- **Why synthetic data?** So I could plant known problems and score the agent against them. And nothing from any employer.
- **What about wrong answers?** Every answer shows what was ruled out, the numbers come straight from the data, and the evals rerun after every change.
- **Cost?** Roughly 10 cents a question. The passcode and question caps keep the demo cheap.
- **What would you build next?** A daily ads.txt sweep posted to Slack, and replaying real past incidents as evals.
