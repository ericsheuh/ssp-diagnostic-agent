"""Phase 4: score the revenue diagnostic against the planted answer key.

For each publisher, Claude runs the Revenue diagnostic prompt using the real MCP
server tools (started locally over stdio), then ends with a machine-readable
verdict. The verdict is compared with data/answer_key.json.

Setup: put ANTHROPIC_API_KEY in .env (never commit it).
Run:   python evals/run_evals.py                 # all 15 publishers, server prompt
       python evals/run_evals.py --app           # the exact system prompt the Streamlit app uses
       python evals/run_evals.py --only P02,P08  # a subset
       python evals/run_evals.py --dry-run       # check wiring, no API calls
Out:   evals/results.md + results.json (server prompt) or results_app.md + results_app.json (--app).
       --app also checks that each answer's TABLE: marker turns into a real table.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
SERVER = ROOT / "server" / "server.py"
KEY = json.loads((ROOT / "data" / "answer_key.json").read_text())
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "app"))

DEFAULT_MODEL = "claude-sonnet-5-5"
MAX_TURNS = 16

LABELS = ["traffic_drop", "ads_txt_missing", "ads_txt_wrong_account_id", "sellers_json_mismatch",
          "floor_raised", "qps_throttle", "deal_ended", "buyer_block", "seasonality", "no_issue"]

# answer-key cause -> labels that must be named
EXPECTED = {
    "traffic_drop": {"traffic_drop"},
    "ads_txt_line_removed": {"ads_txt_missing"},
    "floor_raised": {"floor_raised"},
    "qps_throttle": {"qps_throttle"},
    "deal_expired": {"deal_ended"},
    "seasonality": {"seasonality"},
    "buyer_block": {"buyer_block"},
    "compound_traffic_drop_and_floor_raised": {"traffic_drop", "floor_raised"},
    "sellers_json_mismatch": {"sellers_json_mismatch"},
    "ads_txt_wrong_account_id": {"ads_txt_wrong_account_id"},
    "reseller_only_no_issue": set(),
    "healthy": set(),
}
BENIGN = {"seasonality", "no_issue"}

VERDICT_INSTRUCTIONS = f"""

After your answer, add one final line in exactly this format (no code fence):
VERDICT: {{"primary_causes": [...], "dates": [...]}}
primary_causes uses only these labels: {", ".join(LABELS)}.
List every cause you consider a main driver of the change (a compound case has more than one).
Use ["seasonality"] or ["no_issue"] if nothing publisher-specific happened."""


def score(cause: str, predicted: list[str]) -> tuple[bool, str]:
    pred = set(predicted)
    expected = EXPECTED[cause]
    if not expected:  # healthy / reseller: must not invent a problem
        ok = bool(pred) and pred <= BENIGN
        return ok, "correct: no false alarm" if ok else f"false alarm: {sorted(pred - BENIGN)}"
    missing = expected - pred
    extra = pred - expected - {"seasonality"}
    if not missing and not extra:
        return True, "correct"
    parts = []
    if missing:
        parts.append(f"missed {sorted(missing)}")
    if extra:
        parts.append(f"extra {sorted(extra)}")
    return False, "; ".join(parts)


def parse_verdict(text: str) -> dict | None:
    m = re.search(r"VERDICT:\s*(\{.*\})", text)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def table_ok(answer: str) -> bool:
    """Does the answer's TABLE: marker build a real table from the data?"""
    from server import diagnostics as dx
    from tables import render_markers
    fns = {"get_bid_funnel": lambda a: dx.bid_funnel(a["publisher"], a.get("around_date"), a["days"], a["by"]),
           "get_portfolio_trends": lambda a: dx.portfolio_trends(a["days"])}
    call = lambda n, a: json.loads(json.dumps(fns[n](a), default=str))  # noqa: E731
    body = re.sub(r"^VERDICT:.*$", "", answer, flags=re.MULTILINE)
    return "TABLE:" in body and "| Daily average |" in render_markers(body, call)


async def run_one(client, session, tools, model: str, pub: dict, app: bool = False) -> dict:
    if app:
        from prompts import SYSTEM_PROMPT
        system = SYSTEM_PROMPT + VERDICT_INSTRUCTIONS
        user = f"Troubleshoot {pub['publisher']}: what's wrong, what's causing it, and how do we fix it?"
    else:
        prompt = await session.get_prompt("revenue_diagnostic", {"publisher": pub["publisher"]})
        system, user = None, prompt.messages[0].content.text + VERDICT_INSTRUCTIONS
    messages = [{"role": "user", "content": user}]
    calls, usage = [], {"input_tokens": 0, "output_tokens": 0}
    start = time.time()
    for _ in range(MAX_TURNS):
        extra = {"system": system} if system else {}
        resp = client.messages.create(model=model, max_tokens=2500, tools=tools, messages=messages, **extra)
        usage["input_tokens"] += resp.usage.input_tokens
        usage["output_tokens"] += resp.usage.output_tokens
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason != "tool_use":
            break
        results = []
        for block in resp.content:
            if block.type != "tool_use":
                continue
            calls.append({"tool": block.name, "input": block.input})
            res = await session.call_tool(block.name, block.input)
            text = "\n".join(c.text for c in res.content if getattr(c, "type", "") == "text")
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": text,
                            "is_error": bool(res.is_error)})
        messages.append({"role": "user", "content": results})
    final = "\n".join(b.text for b in messages[-1]["content"] if getattr(b, "type", "") == "text") \
        if messages[-1]["role"] == "assistant" else ""
    verdict = parse_verdict(final) or {"primary_causes": [], "dates": []}
    ok, note = score(pub["cause"], verdict.get("primary_causes", []))
    return {
        "publisher_id": pub["publisher_id"], "publisher": pub["publisher"],
        "planted_cause": pub["cause"], "planted_date": pub["date"],
        "predicted": verdict.get("primary_causes", []), "predicted_dates": verdict.get("dates", []),
        "correct": ok, "note": note, "tool_calls": len(calls),
        "tools_used": [c["tool"] for c in calls], "seconds": round(time.time() - start, 1),
        "usage": usage, "answer": final,
        "table_ok": table_ok(final) if app else None,
    }


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--only", help="comma-separated publisher IDs, e.g. P02,P08")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--app", action="store_true", help="use the Streamlit app's system prompt")
    args = ap.parse_args()
    suffix = "_app" if args.app else ""
    out_md, out_json = ROOT / "evals" / f"results{suffix}.md", ROOT / "evals" / f"results{suffix}.json"

    load_dotenv(ROOT / ".env")
    pubs = [p for p in KEY if not args.only or p["publisher_id"] in args.only.split(",")]

    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)], env=dict(os.environ))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            mcp_tools = (await session.list_tools()).tools
            tools = [{"name": t.name, "description": t.description or "",
                      "input_schema": t.input_schema} for t in mcp_tools]
            if args.dry_run:
                print(f"Wiring OK: {len(tools)} tools, {len(pubs)} publishers to test, model {args.model}")
                return 0
            if not os.getenv("ANTHROPIC_API_KEY"):
                print("ANTHROPIC_API_KEY is not set. Add it to .env (see .env.example).")
                return 1
            import anthropic
            client = anthropic.Anthropic()
            results = []
            for pub in pubs:
                print(f"Running {pub['publisher_id']} {pub['publisher']} ...", flush=True)
                res = await run_one(client, session, tools, args.model, pub, args.app)
                results.append(res)
                mark = "PASS" if res["correct"] else "FAIL"
                tbl = "" if res["table_ok"] is None else (", table ok" if res["table_ok"] else ", NO TABLE")
                print(f"  [{mark}] predicted {res['predicted']} ({res['note']}), "
                      f"{res['tool_calls']} tool calls, {res['seconds']}s{tbl}")

    correct = sum(r["correct"] for r in results)
    problems = [r for r in results if EXPECTED[r["planted_cause"]]]
    clean = [r for r in results if not EXPECTED[r["planted_cause"]]]
    tokens_in = sum(r["usage"]["input_tokens"] for r in results)
    tokens_out = sum(r["usage"]["output_tokens"] for r in results)
    lines = [
        "# Accuracy results", "",
        f"Prompt: {'Streamlit app system prompt' if args.app else 'server revenue_diagnostic prompt'} | "
        f"Model: `{args.model}` | Publishers tested: {len(results)} | "
        f"Run: {time.strftime('%Y-%m-%d %H:%M')}", "",
        f"- **Overall: {correct}/{len(results)} correct**",
        f"- Planted problems diagnosed correctly: {sum(r['correct'] for r in problems)}/{len(problems)}",
        f"- Clean publishers with no false alarm: {sum(r['correct'] for r in clean)}/{len(clean)}",
        f"- Avg tool calls per diagnosis: {sum(r['tool_calls'] for r in results) / max(len(results), 1):.1f}",
        f"- Tokens: {tokens_in:,} in / {tokens_out:,} out",
        *([f"- Answers whose table marker built a real table: "
           f"{sum(bool(r['table_ok']) for r in results)}/{len(results)}"] if args.app else []), "",
        "| Publisher | Planted cause | Predicted | Result | Tool calls |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(f"| {r['publisher_id']} {r['publisher']} | {r['planted_cause']} | "
                     f"{', '.join(r['predicted']) or '(none)'} | "
                     f"{'Pass' if r['correct'] else 'Fail: ' + r['note']} | {r['tool_calls']} |")
    out_md.write_text("\n".join(lines) + "\n")
    out_json.write_text(json.dumps(results, indent=2))
    print(f"\n{correct}/{len(results)} correct. Wrote {out_md.name} and {out_json.name}.")
    return 0 if correct == len(results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
