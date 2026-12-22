"""Fetch, parse and check ads.txt and sellers.json files.

Two modes:
- Mock: fictional .example domains resolve to the mock files in this repo,
  served from GitHub (default) or read locally (MOCK_SOURCE=local).
- Real: any other domain is fetched live from https://<domain>/ads.txt.
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
MOCK_DIR = REPO_ROOT / "mock_files"
MOCK_BASE_URL = os.getenv(
    "MOCK_BASE_URL",
    "https://raw.githubusercontent.com/ericsheuh/ssp-diagnostic-agent/main/mock_files",
)
MOCK_SOURCE = os.getenv("MOCK_SOURCE", "github")  # "github" or "local"
TIMEOUT = 10.0
MAX_ADS_TXT_BYTES = 2_000_000
MAX_SELLERS_JSON_BYTES = 80_000_000  # large SSPs publish very big sellers.json files
USER_AGENT = "ssp-diagnostic-agent/0.1 (portfolio demo; ads.txt checker)"

VALID_RELATIONSHIPS = {"DIRECT", "RESELLER"}


# ---------------------------------------------------------------------------
# Fetching
# ---------------------------------------------------------------------------
@dataclass
class FetchResult:
    ok: bool
    url: str
    text: str = ""
    status_code: int | None = None
    error: str | None = None
    source: str = "real"  # "real", "mock-github" or "mock-local"


def is_mock_domain(domain: str) -> bool:
    return domain.lower().rstrip(".").endswith(".example")


def _fetch_url(url: str, max_bytes: int = MAX_ADS_TXT_BYTES) -> FetchResult:
    try:
        with httpx.Client(timeout=TIMEOUT * 3 if max_bytes > MAX_ADS_TXT_BYTES else TIMEOUT, follow_redirects=True,
                          headers={"User-Agent": USER_AGENT}) as client:
            r = client.get(url)
    except httpx.TimeoutException:
        return FetchResult(False, url, error="timeout")
    except httpx.HTTPError as e:
        return FetchResult(False, url, error=f"connection error: {type(e).__name__}")
    final_url = str(r.url)
    if r.status_code != 200:
        return FetchResult(False, final_url, status_code=r.status_code, error=f"HTTP {r.status_code}")
    if len(r.content) > max_bytes:
        return FetchResult(False, final_url, status_code=200, error=f"file larger than {max_bytes:,} bytes")
    text = r.content.decode("utf-8", errors="replace")
    ctype = r.headers.get("content-type", "")
    # Many sites return their homepage (HTML) instead of a real 404
    if "html" in ctype.lower() or text.lstrip().lower().startswith(("<!doctype", "<html")):
        return FetchResult(False, final_url, status_code=200, error="returned an HTML page, not a text file")
    return FetchResult(True, final_url, text=text, status_code=200)


def _fetch_mock(relative: str, max_bytes: int = MAX_ADS_TXT_BYTES) -> FetchResult:
    if MOCK_SOURCE == "local":
        path = MOCK_DIR / relative
        if not path.exists():
            return FetchResult(False, str(path), error="file not found", source="mock-local")
        return FetchResult(True, str(path), text=path.read_bytes().decode("utf-8"), status_code=200,
                           source="mock-local")
    res = _fetch_url(f"{MOCK_BASE_URL}/{relative}", max_bytes)
    res.source = "mock-github"
    if not res.ok and res.status_code is None and (MOCK_DIR / relative).exists():
        # GitHub unreachable (network issue): fall back to the copy in this repo so a demo never breaks
        path = MOCK_DIR / relative
        return FetchResult(True, str(path), text=path.read_bytes().decode("utf-8"), status_code=200,
                           source="mock-local (GitHub unreachable)")
    return res


# Short in-memory cache so a roster sweep or a repeat visit doesn't refetch the same files.
CACHE_TTL = int(os.getenv("FETCH_CACHE_TTL", "300"))
CACHE_MAX_BYTES = 5_000_000  # very large real sellers.json files are not kept in memory
_cache: dict[str, tuple[float, "FetchResult"]] = {}
_cache_lock = threading.Lock()


def _cached(key: str, fetch) -> FetchResult:
    now = time.time()
    with _cache_lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < CACHE_TTL:
            return hit[1]
    res = fetch()
    if res.ok and len(res.text) <= CACHE_MAX_BYTES:
        with _cache_lock:
            _cache[key] = (now, res)
    return res


def fetch_ads_txt(domain: str) -> FetchResult:
    domain = domain.strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    return _cached(f"ads:{domain}", lambda: _fetch_ads_txt_uncached(domain))


def _fetch_ads_txt_uncached(domain: str) -> FetchResult:
    domain = domain.strip().lower().removeprefix("https://").removeprefix("http://").strip("/")
    if is_mock_domain(domain):
        return _fetch_mock(f"pubs/{domain}/ads.txt")
    res = _fetch_url(f"https://{domain}/ads.txt")
    if not res.ok and not domain.startswith("www."):
        www = _fetch_url(f"https://www.{domain}/ads.txt")
        if www.ok:
            return www
    return res


def fetch_sellers_json(ssp_domain: str) -> FetchResult:
    ssp_domain = ssp_domain.strip().lower()
    return _cached(f"sellers:{ssp_domain}", lambda: _fetch_sellers_json_uncached(ssp_domain))


def _fetch_sellers_json_uncached(ssp_domain: str) -> FetchResult:
    if is_mock_domain(ssp_domain):
        return _fetch_mock(f"{ssp_domain}/sellers.json")
    return _fetch_url(f"https://{ssp_domain}/sellers.json", MAX_SELLERS_JSON_BYTES)


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------
@dataclass
class AdsTxtRecord:
    ad_system_domain: str
    seller_account_id: str
    relationship: str
    cert_id: str | None
    line_no: int
    raw: str


@dataclass
class ParsedAdsTxt:
    records: list[AdsTxtRecord] = field(default_factory=list)
    variables: dict[str, list[str]] = field(default_factory=dict)
    errors: list[dict] = field(default_factory=list)


def parse_ads_txt(text: str) -> ParsedAdsTxt:
    out = ParsedAdsTxt()
    text = text.lstrip("\ufeff")
    for i, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if "=" in line and "," not in line:
            key, _, value = line.partition("=")
            out.variables.setdefault(key.strip().lower(), []).append(value.strip())
            continue
        record_part = line.split(";", 1)[0]  # drop extension fields
        fields = [f.strip() for f in record_part.split(",")]
        if len(fields) < 3:
            out.errors.append({"line_no": i, "raw": raw.strip(), "reason": "fewer than 3 fields"})
            continue
        relationship = fields[2].upper()
        if relationship not in VALID_RELATIONSHIPS:
            out.errors.append({"line_no": i, "raw": raw.strip(),
                               "reason": f"relationship '{fields[2]}' is not DIRECT or RESELLER"})
            continue
        out.records.append(AdsTxtRecord(
            ad_system_domain=fields[0].lower(),
            seller_account_id=fields[1],
            relationship=relationship,
            cert_id=fields[3] if len(fields) > 3 and fields[3] else None,
            line_no=i,
            raw=raw.strip(),
        ))
    return out


def parse_sellers_json(text: str) -> dict:
    doc = json.loads(text)
    sellers = {str(s.get("seller_id")): s for s in doc.get("sellers", [])}
    return {"doc": doc, "by_id": sellers}


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------
def check_ssp_line(parsed: ParsedAdsTxt, ssp_domain: str, account_id: str,
                   expected_relationship: str = "DIRECT") -> dict:
    """Is the SSP listed with the right account ID and relationship?

    status: pass | reseller_only | missing | wrong_account_id | label_conflict
    """
    ssp_domain = ssp_domain.lower()
    expected_relationship = expected_relationship.upper()
    ssp_lines = [r for r in parsed.records if r.ad_system_domain == ssp_domain]
    matches = [r for r in ssp_lines if r.seller_account_id == account_id]

    if not ssp_lines:
        return {"status": "missing", "matched_lines": [],
                "explanation": f"No line for {ssp_domain} in ads.txt. DSPs that enforce ads.txt "
                               f"will treat this inventory as unauthorized."}
    if not matches:
        return {"status": "wrong_account_id", "matched_lines": [asdict(r) for r in ssp_lines],
                "found_account_ids": sorted({r.seller_account_id for r in ssp_lines}),
                "explanation": f"{ssp_domain} is listed, but not with account {account_id}. "
                               f"Bid requests carrying {account_id} will not match."}
    rels = {r.relationship for r in matches}
    if expected_relationship in rels:
        status = "reseller_only" if expected_relationship == "RESELLER" else "pass"
        explanation = ("Authorized as RESELLER: sold through an intermediary. Valid, but less "
                       "direct; some buyers prefer direct paths." if status == "reseller_only"
                       else f"Listed correctly: {ssp_domain}, {account_id}, DIRECT.")
        return {"status": status, "matched_lines": [asdict(r) for r in matches],
                "explanation": explanation}
    return {"status": "label_conflict", "matched_lines": [asdict(r) for r in matches],
            "explanation": f"Account {account_id} is listed as {', '.join(sorted(rels))}, "
                           f"expected {expected_relationship}."}


def check_sellers_entry(sellers: dict, account_id: str, relationship: str,
                        publisher_domain: str | None = None) -> dict:
    """Does sellers.json agree with the ads.txt relationship?

    status: consistent | not_listed | type_mismatch | domain_mismatch
    """
    entry = sellers["by_id"].get(account_id)
    if entry is None:
        return {"status": "not_listed", "entry": None,
                "explanation": f"Account {account_id} is not in the SSP's sellers.json."}
    seller_type = str(entry.get("seller_type", "")).upper()
    expected = {"DIRECT": {"PUBLISHER", "BOTH"}, "RESELLER": {"INTERMEDIARY", "BOTH"}}[relationship.upper()]
    if seller_type not in expected:
        return {"status": "type_mismatch", "entry": entry,
                "explanation": f"ads.txt says {relationship.upper()}, but sellers.json lists account "
                               f"{account_id} as {seller_type}. Buyers checking both files see a conflict."}
    confidential = str(entry.get("is_confidential", 0)) == "1"
    if confidential:
        return {"status": "consistent", "entry": entry, "confidential": True,
                "explanation": f"sellers.json lists {account_id} as {seller_type} (seller identity "
                               f"marked confidential), consistent with ads.txt."}
    if (relationship.upper() == "DIRECT" and publisher_domain and entry.get("domain")
            and not _same_site(entry["domain"], publisher_domain)):
        # Common and usually fine: the seller registered under its parent company's domain.
        return {"status": "consistent_other_domain", "entry": entry,
                "explanation": f"Type matches, but the seller is registered as {entry.get('name')} "
                               f"({entry['domain']}), not {publisher_domain}. Usually a parent "
                               f"company; worth confirming if the name is unfamiliar."}
    return {"status": "consistent", "entry": entry,
            "explanation": f"sellers.json lists {account_id} as {seller_type}, consistent with ads.txt."}


def _same_site(a: str, b: str) -> bool:
    strip = lambda x: x.lower().strip().removeprefix("www.").rstrip("/")
    a, b = strip(a), strip(b)
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def check_publisher(publisher_domain: str, ssp_domain: str, account_id: str,
                    expected_relationship: str = "DIRECT") -> dict:
    """Full authorization check for one publisher: ads.txt line plus sellers.json cross-check."""
    result = {"publisher_domain": publisher_domain, "ssp_domain": ssp_domain,
              "expected_account_id": account_id, "expected_relationship": expected_relationship.upper()}

    ads = fetch_ads_txt(publisher_domain)
    result["ads_txt_url"] = ads.url
    result["source"] = ads.source
    if not ads.ok:
        result.update(status="ads_txt_unavailable",
                      explanation=f"Could not read ads.txt ({ads.error}).")
        return result

    parsed = parse_ads_txt(ads.text)
    line = check_ssp_line(parsed, ssp_domain, account_id, expected_relationship)
    result["ads_txt_check"] = line
    result["parse_errors"] = parsed.errors

    sellers_res = fetch_sellers_json(ssp_domain)
    if not sellers_res.ok:
        result["sellers_json_check"] = {"status": "unavailable", "explanation": sellers_res.error}
        result["status"] = line["status"]
        result["explanation"] = line["explanation"]
        return result
    sellers = parse_sellers_json(sellers_res.text)

    if line["status"] == "wrong_account_id":
        # Who do the IDs that ARE listed belong to?
        owners = {aid: sellers["by_id"].get(aid) for aid in line["found_account_ids"]}
        line["found_id_owners"] = {aid: (o and {"name": o.get("name"), "domain": o.get("domain")})
                                   for aid, o in owners.items()}
        for aid, o in owners.items():
            if o and o.get("domain", "").lower() != publisher_domain.lower():
                line["explanation"] += (f" The listed ID {aid} belongs to a different seller: "
                                        f"{o.get('name')} ({o.get('domain')}). Likely a typo.")

    if line["status"] in ("pass", "reseller_only", "label_conflict"):
        rel = line["matched_lines"][0]["relationship"]
        sj = check_sellers_entry(sellers, account_id, rel, publisher_domain)
    else:
        sj = check_sellers_entry(sellers, account_id, expected_relationship, publisher_domain)
    result["sellers_json_check"] = sj

    if line["status"] == "pass" and sj["status"] in ("type_mismatch", "not_listed"):
        result["status"] = f"sellers_json_{sj['status']}"
        result["explanation"] = sj["explanation"]
    else:
        result["status"] = line["status"]
        result["explanation"] = line["explanation"]
    return result


def lines_for_ssp(publisher_domain: str, ssp_domain: str) -> dict:
    """Real-domain mode: list every line for an SSP in a publisher's ads.txt and
    look each account up in that SSP's sellers.json (no expected ID needed)."""
    ads = fetch_ads_txt(publisher_domain)
    out = {"publisher_domain": publisher_domain, "ssp_domain": ssp_domain, "ads_txt_url": ads.url}
    if not ads.ok:
        out.update(status="ads_txt_unavailable", explanation=f"Could not read ads.txt ({ads.error}).")
        return out
    parsed = parse_ads_txt(ads.text)
    ssp_lines = [r for r in parsed.records if r.ad_system_domain == ssp_domain.lower()]
    out["total_records"] = len(parsed.records)
    if not ssp_lines:
        out.update(status="missing", lines=[],
                   explanation=f"{publisher_domain} does not list {ssp_domain} in ads.txt.")
        return out
    sellers_res = fetch_sellers_json(ssp_domain)
    sellers = parse_sellers_json(sellers_res.text) if sellers_res.ok else None
    rows = []
    for r in ssp_lines:
        row = {"account_id": r.seller_account_id, "relationship": r.relationship, "line_no": r.line_no}
        if sellers:
            row["sellers_json"] = check_sellers_entry(sellers, r.seller_account_id, r.relationship,
                                                      publisher_domain)
        rows.append(row)
    by_id = {}
    for r in ssp_lines:
        by_id.setdefault(r.seller_account_id, set()).add(r.relationship)
    out["conflicting_ids"] = sorted(aid for aid, rels in by_id.items() if len(rels) > 1)
    out["summary"] = {k: sum(1 for row in rows if row.get("sellers_json", {}).get("status") == k)
                      for k in ("consistent", "consistent_other_domain", "type_mismatch", "not_listed")}
    out.update(status="listed", lines=rows,
               sellers_json_available=bool(sellers),
               direct_count=sum(1 for r in ssp_lines if r.relationship == "DIRECT"),
               reseller_count=sum(1 for r in ssp_lines if r.relationship == "RESELLER"))
    return out
