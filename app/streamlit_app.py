"""SSP Diagnostic Agent: Streamlit front end (Winamp theme).

Left: Exchange Z roster with live ads.txt / sellers.json status, read straight from
the hosted MCP server (no AI, no cost). Right: diagnostic console where Claude uses
the same MCP server through the Claude API's MCP connector.

Secrets (Streamlit Cloud) or .env (local): ANTHROPIC_API_KEY, MCP_URL,
MCP_SERVER_TOKEN, APP_PASSCODE.
Run locally: streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import asyncio
import hmac
import json
import os
from pathlib import Path

import httpx
import pandas as pd
import streamlit as st
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

MODEL = "claude-sonnet-5-5"
MCP_BETA = "mcp-client-2025-11-20"
MAX_QUESTIONS = 12  # per browser session, keeps demo costs bounded
SSP_OPTIONS = {"Index Exchange": "indexexchange.com", "PubMatic": "pubmatic.com",
               "Magnite": "rubiconproject.com", "OpenX": "openx.com"}

STATUS_LABEL = {
    "pass": "OK", "reseller_only": "RESELLER", "missing": "MISSING",
    "wrong_account_id": "WRONG ID", "label_conflict": "LABEL CONFLICT",
    "sellers_json_type_mismatch": "SELLERS.JSON", "sellers_json_not_listed": "SELLERS.JSON",
    "ads_txt_unavailable": "NO FILE",
}

SYSTEM_PROMPT = """You are the diagnostic assistant for Exchange Z, a fictional SSP with synthetic data.
Your users are account managers and supply ops, mostly non-technical.
Use the ssp MCP tools; never invent numbers. Treat the data's as-of date as today.

To explain a revenue change, work in this order: find_revenue_shifts; compare_to_market around
each shift; check_authorization; get_traffic_trend; get_bid_funnel around each shift (by dsp,
and by deal if the publisher has deals); get_change_log. If find_revenue_shifts finds no
publisher-specific shift, confirm with compare_to_market and explain it as market-wide.

Answer format: a one-line answer in bold first, then "Causes": only actual causes of the change,
ranked, each with its date and supporting numbers (put the market comparison inside the evidence,
not as its own cause), then a short "Ruled out" list, then the recommended next step.
Keep it short and plain.
For authorization problems, offer to draft the fix (draft_fix_message).
Real (non-.example) domains can be checked with check_real_domain; that returns authorization
facts only, never revenue."""


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
def secret(name: str) -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.getenv(name, "")


MCP_URL = secret("MCP_URL").rstrip("/")
MCP_TOKEN = secret("MCP_SERVER_TOKEN")
PASSCODE = secret("APP_PASSCODE")
API_KEY = secret("ANTHROPIC_API_KEY")


# ---------------------------------------------------------------------------
# MCP server calls (no Claude)
# ---------------------------------------------------------------------------
def wake_server() -> bool:
    try:
        r = httpx.get(f"{MCP_URL}/health", timeout=90)
        return r.status_code == 200
    except httpx.HTTPError:
        return False


async def _call_tool_async(name: str, args: dict) -> dict:
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

    import httpx2  # the HTTP library the MCP SDK uses for its client

    client = create_mcp_http_client(headers={"Authorization": f"Bearer {MCP_TOKEN}"},
                                    timeout=httpx2.Timeout(120.0))
    async with client:
        async with streamable_http_client(f"{MCP_URL}/mcp", http_client=client) as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                res = await s.call_tool(name, args)
                if res.is_error:
                    raise RuntimeError(res.content[0].text if res.content else "tool error")
                data = res.structured_content or json.loads(res.content[0].text)
                return data.get("result", data) if isinstance(data, dict) else data


def call_tool(name: str, args: dict | None = None) -> dict:
    return asyncio.run(_call_tool_async(name, args or {}))


@st.cache_data(ttl=900, show_spinner=False)
def load_roster() -> pd.DataFrame:
    pubs = call_tool("list_publishers")["publishers"]
    sweep = call_tool("check_roster")
    status = {r["publisher"].split(" ", 1)[0]: (r["status"], r["explanation"])
              for r in sweep["issues"] + sweep["informational"]}
    rows = []
    for p in pubs:
        st_code, expl = status.get(p["publisher_id"], ("pass", "ads.txt and sellers.json agree."))
        rows.append({"ID": p["publisher_id"], "Publisher": p["name"], "Domain": p["domain"],
                     "Vertical": p["vertical"], "Status": STATUS_LABEL.get(st_code, st_code.upper()),
                     "Detail": expl})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Claude (MCP connector)
# ---------------------------------------------------------------------------
def ask_claude(question: str) -> tuple[str, list[dict]]:
    import anthropic

    client = anthropic.Anthropic(api_key=API_KEY)
    history = [{"role": m["role"], "content": m["content"]} for m in st.session_state.chat[-6:]]
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=3000,
        system=SYSTEM_PROMPT,
        betas=[MCP_BETA],
        mcp_servers=[{"type": "url", "url": f"{MCP_URL}/mcp", "name": "ssp",
                      "authorization_token": MCP_TOKEN}],
        tools=[{"type": "mcp_toolset", "mcp_server_name": "ssp"}],
        messages=history + [{"role": "user", "content": question}],
    )
    tools = [{"tool": b.name, "input": b.input} for b in resp.content if b.type == "mcp_tool_use"]
    text = "\n".join(b.text for b in resp.content if b.type == "text").strip()
    return text or "No answer returned.", tools


# ---------------------------------------------------------------------------
# Look and feel
# ---------------------------------------------------------------------------
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=VT323&display=swap');
.stApp { background: #14141a; }
.block-container { padding-top: 3.2rem; max-width: 1400px; }
.wa-window { background: linear-gradient(180deg,#3b3b4a 0%,#2a2a35 100%);
  border: 2px solid #55556a; border-right-color:#14141a; border-bottom-color:#14141a;
  padding: 0 0 10px 0; margin-bottom: 14px; }
.wa-title { background: linear-gradient(90deg,#1f2a5c,#4a5a9c,#1f2a5c); color:#e8d44d;
  font: bold 12px Tahoma, Verdana, sans-serif; letter-spacing: 2px; padding: 3px 8px;
  text-align: center; border-bottom: 1px solid #14141a; }
.wa-lcd { background:#000; color:#00e000; font-family:'VT323',monospace; font-size:24px;
  border: 2px inset #55556a; padding: 6px 12px; margin: 10px 10px 0 10px; line-height:1.15; }
.wa-lcd small { color:#00a000; font-size:18px; }
.wa-label { color:#9a9ab0; font: 11px Tahoma, Verdana, sans-serif; text-transform:uppercase;
  letter-spacing:1px; margin: 8px 0 2px 0; }
.wa-tools { background:#000; color:#00c000; font-family:'VT323',monospace; font-size:18px;
  border:1px solid #333; padding:6px 10px; margin: 6px 0; }
div.stButton > button { background: linear-gradient(180deg,#4a4a5a,#2c2c38); color:#e0e0e0;
  border: 1px solid #66667a; border-radius: 0; font: 12px Tahoma, Verdana, sans-serif; }
div.stButton > button:hover { border-color:#00d400; color:#00ff00; }
[data-testid="stChatMessage"] { background:#20202a; border:1px solid #33334a; }
</style>
"""

STATUS_COLORS = {"OK": "#00d400", "RESELLER": "#e8d44d"}


def color_status(val: str) -> str:
    return f"color: {STATUS_COLORS.get(val, '#ff5050')}; font-weight: bold"


def window(title: str):
    """Winamp-style title bar for a panel (Streamlit can't wrap widgets in raw HTML)."""
    st.markdown(f'<div class="wa-title">{title}</div>', unsafe_allow_html=True)


def end_window():
    st.write("")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
def main():
    st.set_page_config(page_title="SSP Diagnostic Agent", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.session_state.setdefault("chat", [])
    st.session_state.setdefault("unlocked", False)
    st.session_state.setdefault("asked", 0)

    if not (MCP_URL and MCP_TOKEN):
        st.error("Server settings are missing. Set MCP_URL and MCP_SERVER_TOKEN.")
        st.stop()

    st.markdown('<div class="wa-lcd">SSP DIAGNOSTIC AGENT &nbsp;::&nbsp; EXCHANGE Z<br>'
                '<small>WHY DID THIS PUBLISHER\'S REVENUE DROP? &nbsp;|&nbsp; SYNTHETIC DATA AS OF '
                '2026-01-12 &nbsp;|&nbsp; MCP SERVER ON RENDER</small></div>', unsafe_allow_html=True)
    st.write("")

    if "server_awake" not in st.session_state:
        with st.spinner("Waking the MCP server (free hosting sleeps when idle; up to a minute)..."):
            st.session_state.server_awake = wake_server()
    if not st.session_state.server_awake:
        st.error("The MCP server did not respond. Refresh the page to try again.")
        st.stop()

    left, right = st.columns([5, 7], gap="medium")

    # ----------------------------- Roster -----------------------------
    with left:
        window("EXCHANGE Z ROSTER")
        try:
            with st.spinner("Checking every publisher's ads.txt and sellers.json..."):
                roster = load_roster()
        except Exception as e:  # noqa: BLE001
            st.error(f"Could not load the roster from the MCP server: {e}")
            st.stop()
        issues = roster[~roster.Status.isin(["OK", "RESELLER"])]
        st.markdown(f'<div class="wa-tools">AUTHORIZATION: {len(roster) - len(issues)} OK &nbsp;|&nbsp; '
                    f'{len(issues)} NEED A FIX</div>', unsafe_allow_html=True)
        st.write("")
        st.dataframe(roster[["ID", "Publisher", "Vertical", "Status"]].style.map(color_status, subset=["Status"]),
                     hide_index=True, width="stretch", height=565)
        with st.expander("What the statuses mean"):
            st.markdown("- **OK**: Exchange Z is listed correctly in ads.txt and sellers.json agrees.\n"
                        "- **RESELLER**: authorized through an intermediary. Valid, less direct.\n"
                        "- **MISSING / WRONG ID / SELLERS.JSON**: buyers may treat the inventory as "
                        "unauthorized. Ask the console why revenue dropped.")
            for _, r in issues.iterrows():
                st.markdown(f"**{r.ID} {r.Publisher}:** {r.Detail}")
        st.caption("Status comes straight from the MCP server's check_roster tool. No AI involved.")
        end_window()

        window("REAL DOMAIN CHECK")
        st.markdown('<div class="wa-label">Check a real publisher\'s ads.txt against an SSP\'s '
                    'sellers.json</div>', unsafe_allow_html=True)
        c1, c2 = st.columns([3, 2])
        domain = c1.text_input("Publisher domain", value="nytimes.com", label_visibility="collapsed")
        ssp_name = c2.selectbox("SSP", list(SSP_OPTIONS), label_visibility="collapsed")
        if st.button("Run live check", width="stretch"):
            with st.spinner(f"Fetching {domain}/ads.txt and {SSP_OPTIONS[ssp_name]}/sellers.json..."):
                try:
                    res = call_tool("check_real_domain", {"domain": domain.strip(),
                                                          "ssp_domain": SSP_OPTIONS[ssp_name]})
                except Exception as e:  # noqa: BLE001
                    res = {"status": "error", "explanation": str(e)}
            if res.get("status") != "listed":
                st.warning(res.get("explanation", "No result."))
            else:
                s = res.get("summary", {})
                st.markdown(f'<div class="wa-tools">{res["total_records"]} LINES IN ADS.TXT | '
                            f'{ssp_name.upper()}: {res["direct_count"]} DIRECT, {res["reseller_count"]} '
                            f'RESELLER<br>SELLERS.JSON: {s.get("consistent", 0) + s.get("consistent_other_domain", 0)} '
                            f'CONSISTENT, {s.get("type_mismatch", 0)} TYPE MISMATCH, '
                            f'{s.get("not_listed", 0)} NOT LISTED</div>', unsafe_allow_html=True)
                if res.get("conflicting_ids"):
                    st.markdown(f"IDs listed as both DIRECT and RESELLER: "
                                f"`{', '.join(res['conflicting_ids'])}`")
                rows = [{"Account": l["account_id"], "Type": l["relationship"],
                         "sellers.json": l.get("sellers_json", {}).get("status", "n/a"),
                         "Seller": (l.get("sellers_json", {}).get("entry") or {}).get("name", "")}
                        for l in res["lines"]]
                st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=220)
        end_window()

    # ----------------------------- Console -----------------------------
    with right:
        window("DIAGNOSTIC CONSOLE")
        if not st.session_state.unlocked:
            st.markdown('<div class="wa-label">Live Claude answers need a passcode. '
                        'Request one from Eric Shia on LinkedIn.</div>', unsafe_allow_html=True)
            code = st.text_input("Passcode", type="password", label_visibility="collapsed",
                                 placeholder="Enter passcode")
            if st.button("Unlock"):
                if PASSCODE and hmac.compare_digest(code, PASSCODE):
                    st.session_state.unlocked = True
                    st.rerun()
                else:
                    st.error("That passcode didn't work.")
            st.markdown("While locked, the roster and the real-domain check still work. "
                        "They call the MCP server directly.")
            sample = json.loads((Path(__file__).resolve().parent / "sample_diagnosis.json").read_text())
            st.markdown('<div class="wa-label">Saved example: what an unlocked diagnosis looks like</div>',
                        unsafe_allow_html=True)
            with st.chat_message("user"):
                st.markdown(sample["question"])
            with st.chat_message("assistant"):
                st.markdown('<div class="wa-tools">MCP TOOLS CALLED: ' + " > ".join(sample["tools"]) +
                            "</div>", unsafe_allow_html=True)
                st.markdown(sample["answer"])
                st.caption(sample["source"])
            end_window()
            return

        names = roster.ID + "  " + roster.Publisher
        default = int(names[roster.ID == issues.ID.iloc[0]].index[0]) if len(issues) else 0
        c1, c2 = st.columns([3, 2])
        pick = c1.selectbox("Publisher", names, index=default, label_visibility="collapsed")
        preset = None
        if c2.button("Why did revenue drop?", width="stretch"):
            preset = f"Why did {pick.split('  ', 1)[1]}'s revenue drop? Run the full revenue diagnostic."
        c3, c4 = st.columns(2)
        if c3.button("Run weekly authorization sweep", width="stretch"):
            preset = ("Run the weekly authorization sweep. List what needs fixing, who fixes it, and "
                      "the revenue impact for each flagged publisher.")
        if c4.button("Clear conversation", width="stretch"):
            st.session_state.chat = []
            st.rerun()

        for m in st.session_state.chat:
            with st.chat_message(m["role"]):
                if m.get("tools"):
                    st.markdown('<div class="wa-tools">MCP TOOLS CALLED: ' +
                                " > ".join(t["tool"] for t in m["tools"]) + "</div>",
                                unsafe_allow_html=True)
                st.markdown(m["content"])

        question = st.chat_input("Ask about any Exchange Z publisher, or a real domain's ads.txt")
        question = preset or question
        if question:
            if st.session_state.asked >= MAX_QUESTIONS:
                st.warning("Question limit reached for this session. Refresh to start over.")
            else:
                st.session_state.asked += 1
                with st.chat_message("user"):
                    st.markdown(question)
                with st.chat_message("assistant"):
                    with st.spinner("Claude is calling the MCP tools..."):
                        try:
                            answer, tools = ask_claude(question)
                        except Exception as e:  # noqa: BLE001
                            answer, tools = f"Something went wrong: {e}", []
                    if tools:
                        st.markdown('<div class="wa-tools">MCP TOOLS CALLED: ' +
                                    " > ".join(t["tool"] for t in tools) + "</div>",
                                    unsafe_allow_html=True)
                    st.markdown(answer)
                st.session_state.chat += [{"role": "user", "content": question},
                                          {"role": "assistant", "content": answer, "tools": tools}]
        end_window()


main()
