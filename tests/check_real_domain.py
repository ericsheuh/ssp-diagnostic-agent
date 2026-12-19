"""Live check on real publisher domains (run on your own computer).

Usage:
  python tests/check_real_domain.py                       # default sample
  python tests/check_real_domain.py cnn.com indexexchange.com
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from server import adstxt  # noqa: E402

SAMPLES = [
    ("cnn.com", "indexexchange.com"),
    ("nytimes.com", "pubmatic.com"),
    ("espn.com", "rubiconproject.com"),  # Magnite appears as rubiconproject.com in ads.txt
]


def show(domain: str, ssp: str) -> None:
    res = adstxt.lines_for_ssp(domain, ssp)
    print(f"\n=== {domain} via {ssp} ===")
    print(f"ads.txt: {res.get('ads_txt_url')}  status: {res['status']}")
    if res["status"] != "listed":
        print(res.get("explanation"))
        return
    print(f"{res['total_records']} total lines; {ssp}: {res['direct_count']} DIRECT, "
          f"{res['reseller_count']} RESELLER; sellers.json readable: {res['sellers_json_available']}")
    print(f"sellers.json findings: {res['summary']}")
    if res["conflicting_ids"]:
        print(f"IDs listed as both DIRECT and RESELLER: {', '.join(res['conflicting_ids'])}")
    for row in res["lines"][:8]:
        sj = row.get("sellers_json", {})
        entry = sj.get("entry") or {}
        print(f"  {row['account_id']:<24} {row['relationship']:<9} sellers.json: "
              f"{sj.get('status', 'n/a'):<16} {entry.get('name', '')}")
    if len(res["lines"]) > 8:
        print(f"  ... {len(res['lines']) - 8} more")


if __name__ == "__main__":
    pairs = [tuple(sys.argv[1:3])] if len(sys.argv) >= 3 else SAMPLES
    for d, s in pairs:
        show(d, s)
