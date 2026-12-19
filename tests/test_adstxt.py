"""Checks the parser and authorization checks against every mock publisher.

Run: MOCK_SOURCE=local python tests/test_adstxt.py      (offline, reads repo files)
     python tests/test_adstxt.py                        (fetches mock files from GitHub)
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server import adstxt  # noqa: E402

EXPECTED = {
    "P02": "missing",
    "P09": "sellers_json_type_mismatch",
    "P10": "wrong_account_id",
    "P11": "reseller_only",
}

PARSE_CASES = [
    ("\ufeffexchangez.example, EZ-1, DIRECT\n", 1, "BOM"),
    ("a.example, 1, DIRECT\r\nb.example, 2, RESELLER\r\n", 2, "CRLF"),
    ("ExchangeZ.Example ,  EZ-1 ,direct", 1, "case and spacing"),
    ("x.example,\t1,\tDIRECT\t# note", 1, "tabs and inline comment"),
    ("x.example, 1, DIRECT;ext-data", 1, "extension field"),
    ("contact=ops@x.example\nOWNERDOMAIN=x.example", 0, "variables only"),
    ("x.example, 1", 0, "too few fields"),
    ("x.example, 1, PARTNER", 0, "bad relationship"),
]


def main() -> int:
    failures = 0
    for text, n, label in PARSE_CASES:
        got = len(adstxt.parse_ads_txt(text).records)
        ok = got == n
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] parse: {label} -> {got} records (expected {n})")

    db = Path(__file__).resolve().parent.parent / "data" / "ssp.db"
    con = sqlite3.connect(db)
    ssp_domain = con.execute("SELECT domain FROM ssp").fetchone()[0]
    pubs = con.execute("SELECT publisher_id, domain, seller_account_id, ads_txt_relationship "
                       "FROM publishers ORDER BY 1").fetchall()
    for pid, domain, account_id, rel in pubs:
        res = adstxt.check_publisher(domain, ssp_domain, account_id, rel)
        want = EXPECTED.get(pid, "pass")
        ok = res["status"] == want
        failures += not ok
        print(f"[{'PASS' if ok else 'FAIL'}] {pid} {domain}: {res['status']} (expected {want})")
        if pid in EXPECTED or not ok:
            print(f"         {res['explanation']}")
    print(f"\n{'All checks passed' if not failures else f'{failures} failure(s)'} "
          f"(source: {adstxt.MOCK_SOURCE})")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
