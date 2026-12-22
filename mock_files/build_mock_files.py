"""Build mock ads.txt files (one per fictional publisher) and Exchange Z's sellers.json.

The files mirror the planted scenarios in data/answer_key.json:
  P02  Exchange Z line removed during a site migration
  P09  ads.txt says DIRECT, but sellers.json lists the account as INTERMEDIARY
  P10  Exchange Z line present with the wrong account ID (typo)
  P11  authorized as RESELLER through an intermediary (correct, informational)
Everything else passes. Files include real-world formatting quirks on purpose:
comments, odd spacing, mixed case, CRLF line endings, a BOM, stale partner lines.

Run: python mock_files/build_mock_files.py
"""

import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT.parent / "data" / "ssp.db"
SSP = "exchangez.example"

# Other fictional SSPs that show up in publishers' files
OTHER_SSPS = [
    ("adexchange-north.example", "AN", "a1b2c3d4"),
    ("bidhaus.example", "BH", None),
    ("openline-ssp.example", "OL", "f00dcafe"),
]

INTERMEDIARY = {"seller_id": "EZ-20011", "name": "Lakeview Media Partners",
                "domain": "lakeviewmedia.example", "seller_type": "INTERMEDIARY"}


def other_lines(n: int) -> list[str]:
    lines = []
    for domain, prefix, cert in OTHER_SSPS:
        line = f"{domain}, {prefix}-{4000 + n * 7}, DIRECT"
        if cert:
            line += f", {cert}"
        lines.append(line)
    return lines


def ads_txt_for(pid: str, domain: str, seller_id: str) -> tuple[str, str]:
    """Return (file text, newline style) for one publisher."""
    n = int(pid[1:])
    head = [f"# ads.txt for {domain}", "# Authorized digital sellers", ""]
    ez_line = f"{SSP}, {seller_id}, DIRECT, ez7f3a9c"
    others = other_lines(n)
    tail = ["", f"contact=adops@{domain}", f"OWNERDOMAIN={domain}"]
    newline = "\n"

    if pid == "P02":  # line removed in a site migration
        body = ["# updated 2026-11-20 after site migration", *others]
    elif pid == "P10":  # wrong account ID: digits transposed
        wrong = seller_id[:-2] + seller_id[-1] + seller_id[-2] if seller_id[-1] != seller_id[-2] else seller_id + "0"
        body = [f"{SSP}, {wrong}, DIRECT, ez7f3a9c", *others]
    elif pid == "P11":  # authorized through an intermediary
        body = [f"{SSP}, {INTERMEDIARY['seller_id']}, RESELLER, ez7f3a9c  # via Lakeview Media Partners",
                *others[:2]]
    elif pid == "P04":  # quirks: uppercase, extra spaces, lowercase relationship
        body = [f"ExchangeZ.Example ,  {seller_id} ,direct", *others]
    elif pid == "P06":  # quirks: tabs and inline comments, stale partner
        body = [f"{SSP},\t{seller_id},\tDIRECT\t# primary SSP", *others,
                "# old partner, removed from contract in 2024", "retiredssp.example, RS-1182, RESELLER"]
    elif pid == "P08":  # quirk: Windows line endings
        body = [ez_line, *others]
        newline = "\r\n"
    elif pid == "P13":  # quirk: subdomain declaration + extension field
        body = [ez_line + ";extension-data", *others, "subdomain=news.evergreenhealth.example"]
    else:
        body = [ez_line, *others]

    text = newline.join(head + body + tail) + newline
    if pid == "P12":  # quirk: byte order mark at the start of the file
        text = "\ufeff" + text
    return text, newline


def main():
    con = sqlite3.connect(DB)
    pubs = con.execute(
        "SELECT publisher_id, name, domain, seller_account_id, ads_txt_relationship FROM publishers ORDER BY 1"
    ).fetchall()
    con.close()

    for pid, _name, domain, seller_id, _rel in pubs:
        text, newline = ads_txt_for(pid, domain, seller_id)
        out = ROOT / "pubs" / domain / "ads.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(text.encode("utf-8"))

    sellers = []
    for pid, name, domain, seller_id, rel in pubs:
        if rel == "RESELLER":
            continue  # this publisher reaches Exchange Z through the intermediary
        seller_type = "INTERMEDIARY" if pid == "P09" else "PUBLISHER"  # P09: planted mismatch
        sellers.append({"seller_id": seller_id, "name": name, "domain": domain, "seller_type": seller_type})
    sellers.append(INTERMEDIARY)
    # stale entry: publisher churned but never removed (self-audit finding)
    sellers.append({"seller_id": "EZ-10099", "name": "Old Harbor Gazette",
                    "domain": "oldharborgazette.example", "seller_type": "PUBLISHER"})

    doc = {
        "contact_email": "supply@exchangez.example",
        "contact_address": "Exchange Z (fictional SSP for a portfolio demo)",
        "version": "1.0",
        "identifiers": [{"name": "TAG-ID", "value": "ez7f3a9c"}],
        "sellers": sellers,
    }
    out = ROOT / SSP / "sellers.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2) + "\n")
    print(f"Wrote {len(pubs)} ads.txt files and sellers.json with {len(sellers)} sellers")


if __name__ == "__main__":
    main()
