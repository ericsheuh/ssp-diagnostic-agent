"""Generate the synthetic SSP database for Exchange Z.

Everything here is fictional: the SSP, publishers (.example domains), DSPs and
all numbers. Each publisher gets one planted root cause (or none, for controls),
and answer_key.json records the ground truth for accuracy testing in Phase 4.

Run:  python data/generate_data.py
Out:  data/ssp.db, data/answer_key.json
"""

import json
import sqlite3
from datetime import date, timedelta
from pathlib import Path

import numpy as np

SEED = 42
# The scenarios below are written on a fixed "story" calendar (Oct 15, 2025 to Jan 12, 2026).
# When the database is written, every date moves forward SHIFT_WEEKS whole weeks so the data
# looks recent. Whole weeks keep weekdays lined up, so every number stays identical.
START = date(2025, 10, 15)
DAYS = 90
STORY_END = START + timedelta(days=DAYS - 1)  # 2026-01-12 on the story calendar
SHIFT_WEEKS = 49                              # data ends 2026-12-21
SHIFT = timedelta(weeks=SHIFT_WEEKS)
AS_OF = STORY_END + SHIFT


def out(x) -> str:
    """Story-calendar date (date or 'YYYY-MM-DD') -> the date written to the database."""
    day = x if isinstance(x, date) else date.fromisoformat(x)
    return (day + SHIFT).isoformat()


def out_label(x: str) -> str:
    """'2025-12-16' -> 'Nov 24' style label on the shifted calendar."""
    day = date.fromisoformat(out(x))
    return f"{day:%b} {day.day}"

SSP_NAME = "Exchange Z"
SSP_DOMAIN = "exchangez.example"
DSPS = ["DSP Alpha", "DSP Bravo", "DSP Charlie", "DSP Delta", "DSP Echo"]
# share of each DSP's demand: bid rate and typical bid CPM
DSP_PROFILE = {
    "DSP Alpha":   {"bid_rate": 0.22, "cpm": 3.6},
    "DSP Bravo":   {"bid_rate": 0.18, "cpm": 3.2},
    "DSP Charlie": {"bid_rate": 0.15, "cpm": 3.9},
    "DSP Delta":   {"bid_rate": 0.12, "cpm": 2.9},
    "DSP Echo":    {"bid_rate": 0.10, "cpm": 3.4},
}

OUT_DIR = Path(__file__).resolve().parent
DB_PATH = OUT_DIR / "ssp.db"
KEY_PATH = OUT_DIR / "answer_key.json"


def d(s: str) -> date:
    return date.fromisoformat(s)


# ---------------------------------------------------------------------------
# Publishers and planted scenarios
# ---------------------------------------------------------------------------
# relationship = how the publisher's ads.txt should list Exchange Z
PUBLISHERS = [
    # id,   name,                    domain,                       vertical,  page views/day, floor, relationship
    ("P01", "Riverton Ledger",       "rivertonledger.example",     "News",       900_000, 2.00, "DIRECT"),
    ("P02", "Summit Trail Weekly",   "summittrail.example",        "Outdoors",   400_000, 2.00, "DIRECT"),
    ("P03", "Kitchen Table Daily",   "kitchentabledaily.example",  "Food",       650_000, 2.00, "DIRECT"),
    ("P04", "Gridiron Pulse",        "gridironpulse.example",      "Sports",   1_200_000, 2.25, "DIRECT"),
    ("P05", "Harbor Home & Garden",  "harborhome.example",         "Home",       350_000, 2.00, "DIRECT"),
    ("P06", "Pixel Patch Gaming",    "pixelpatch.example",         "Gaming",     800_000, 1.75, "DIRECT"),
    ("P07", "Metro Money Brief",     "metromoneybrief.example",    "Finance",    300_000, 2.50, "DIRECT"),
    ("P08", "Coastline Travel Co",   "coastlinetravel.example",    "Travel",     500_000, 2.00, "DIRECT"),
    ("P09", "Northside Parenting",   "northsideparenting.example", "Family",     450_000, 2.00, "DIRECT"),
    ("P10", "Velocity Auto Review",  "velocityauto.example",       "Auto",       550_000, 2.25, "DIRECT"),
    ("P11", "Lakeshore Recipes Hub", "lakeshorerecipes.example",   "Food",       250_000, 1.50, "RESELLER"),
    ("P12", "Brightside Tech Notes", "brightsidetech.example",     "Tech",       700_000, 2.25, "DIRECT"),
    ("P13", "Evergreen Health Wire", "evergreenhealth.example",    "Health",     600_000, 2.00, "DIRECT"),
    ("P14", "Courtside Hoops",       "courtsidehoops.example",     "Sports",     750_000, 2.00, "DIRECT"),
    ("P15", "Starlight Style",       "starlightstyle.example",     "Fashion",    500_000, 2.00, "DIRECT"),
]

SCENARIOS = {
    "P01": {"cause": "traffic_drop", "date": "2025-12-10",
            "signature": "Page views and ad requests fall about 45%; bid rate and win rate stay normal."},
    "P02": {"cause": "ads_txt_line_removed", "date": "2025-12-12",
            "signature": "Ad requests steady; bids from every DSP drop sharply the same day; ads.txt no longer lists Exchange Z."},
    "P03": {"cause": "floor_raised", "date": "2025-12-09",
            "signature": "Bids steady; win rate drops; change log shows open-auction floor raised from $2.00 to $4.50."},
    "P04": {"cause": "qps_throttle", "date": "2025-12-11",
            "signature": "Requests sent to DSP Bravo (the biggest buyer) flatten at a cap; other DSPs normal; QPS limit logged."},
    "P05": {"cause": "deal_expired", "date": "2025-12-15",
            "signature": "PMP deal with DSP Charlie ends; its impressions go to zero; open auction unchanged."},
    "P06": {"cause": "seasonality", "date": "2026-01-01",
            "signature": "Revenue softens after the seasonal peak in line with every other publisher; no publisher-specific change."},
    "P07": {"cause": "buyer_block", "date": "2025-12-14",
            "signature": "DSP Alpha wins drop to near zero; block logged; other DSPs normal."},
    "P08": {"cause": "compound_traffic_drop_and_floor_raised", "date": "2025-12-16",
            "signature": "Traffic falls about 30% on {d1}, then floor raised from $2.00 to $4.00 on {d2}; two separate causes."},
    "P09": {"cause": "sellers_json_mismatch", "date": "2025-12-13",
            "signature": "ads.txt says DIRECT but sellers.json lists the account as INTERMEDIARY; DSP Alpha and DSP Echo cut bids about 60%."},
    "P10": {"cause": "ads_txt_wrong_account_id", "date": "2025-12-11",
            "signature": "Ad requests steady; bids from every DSP drop sharply; ads.txt lists Exchange Z with the wrong account ID."},
    "P11": {"cause": "reseller_only_no_issue", "date": None,
            "signature": "Authorized as RESELLER through an intermediary; lower CPMs all period; informational, not a drop."},
    "P12": {"cause": "healthy", "date": None, "signature": "No issue beyond normal seasonality."},
    "P13": {"cause": "healthy", "date": None, "signature": "No issue beyond normal seasonality."},
    "P14": {"cause": "healthy", "date": None, "signature": "No issue beyond normal seasonality."},
    "P15": {"cause": "healthy", "date": None, "signature": "No issue beyond normal seasonality."},
}

# PMP deals: (deal_id, publisher, dsp, floor, start, end)
DEALS = [
    ("EZ-D-1001", "P01", "DSP Alpha",   5.00, "2025-10-01", "2026-03-31"),
    ("EZ-D-1002", "P04", "DSP Charlie", 6.00, "2025-10-01", "2026-03-31"),
    ("EZ-D-1003", "P05", "DSP Charlie", 5.50, "2025-09-01", "2025-12-15"),  # expires: scenario P05
    ("EZ-D-1004", "P05", "DSP Alpha",   4.50, "2025-10-01", "2026-03-31"),
    ("EZ-D-1005", "P07", "DSP Echo",    7.00, "2025-10-01", "2026-03-31"),
    ("EZ-D-1006", "P08", "DSP Bravo",   5.00, "2025-10-01", "2026-03-31"),
    ("EZ-D-1007", "P12", "DSP Alpha",   5.50, "2025-10-01", "2026-03-31"),
    ("EZ-D-1008", "P13", "DSP Charlie", 6.50, "2025-10-01", "2026-03-31"),
    ("EZ-D-1009", "P14", "DSP Bravo",   5.00, "2025-10-01", "2026-03-31"),
    ("EZ-D-1010", "P15", "DSP Echo",    4.50, "2025-10-01", "2026-03-31"),
]

CHANGE_LOG = [
    ("2025-12-09", "P03", "floor", "Open-auction floor changed from $2.00 to $4.50 (requested by publisher)"),
    ("2025-12-11", "P04", "qps_limit", "QPS limit set on DSP Bravo for this publisher: capped at 6 QPS (about 500K requests/day)"),
    ("2025-12-14", "P07", "block", "DSP Alpha blocked for this publisher (advertiser quality complaint)"),
    ("2025-12-15", "P05", "deal_status", "Deal EZ-D-1003 (DSP Charlie) reached end date and expired"),
    ("2025-12-18", "P08", "floor", "Open-auction floor changed from $2.00 to $4.00 (requested by publisher)"),
    # routine noise so the log is not only answers
    ("2025-11-03", "P12", "floor", "Open-auction floor changed from $2.00 to $2.25"),
    ("2025-11-20", "P14", "deal_status", "Deal EZ-D-1009 (DSP Bravo) budget increased"),
    ("2025-12-02", "P06", "qps_limit", "QPS limit on DSP Echo raised from 1,500 to 3,000 QPS"),
    ("2025-12-05", "P10", "deal_status", "Deal proposal with DSP Delta declined by buyer"),
]


# ---------------------------------------------------------------------------
# Market model
# ---------------------------------------------------------------------------
def demand_factor(day: date) -> float:
    """Seasonal buyer demand on the story calendar: a ramp, a peak, then softening."""
    if day < d("2025-11-01"):
        return 1.00
    if day < d("2025-11-24"):
        return 1.10
    if day <= d("2025-12-22"):
        return 1.30
    if day <= d("2025-12-31"):
        return 1.05
    return 0.72


def traffic_factor(day: date) -> float:
    weekday = 0.85 if day.weekday() >= 5 else 1.0
    holiday = 0.9 if d("2025-12-24") <= day <= d("2025-12-26") else 1.0
    return weekday * holiday


def win_rate_for_floor(floor: float, cpm: float) -> float:
    """Share of bids that clear the floor and win."""
    clear = 1.0 / (1.0 + np.exp(2.2 * (floor - cpm)))
    return 0.45 * clear


def build():
    rng = np.random.default_rng(SEED)
    days = [START + timedelta(days=i) for i in range(DAYS)]

    floors = {p[0]: p[5] for p in PUBLISHERS}
    rows_supply, rows_funnel = [], []

    for pid, _name, _domain, _vert, base_pv, base_floor, rel in PUBLISHERS:
        pub_cpm_mult = 0.75 if rel == "RESELLER" else rng.uniform(0.9, 1.15)
        for day in days:
            # ---------------- traffic ----------------
            pv = base_pv * traffic_factor(day) * rng.normal(1.0, 0.04)
            if pid == "P01" and day >= d("2025-12-10"):
                pv *= 0.55
            if pid == "P08" and day >= d("2025-12-16"):
                pv *= 0.70
            ad_requests = pv * 2.4

            floor = base_floor
            if pid == "P03" and day >= d("2025-12-09"):
                floor = 4.50
            if pid == "P08" and day >= d("2025-12-18"):
                floor = 4.00

            rows_supply.append((day.isoformat(), pid, int(pv), int(ad_requests)))

            demand = demand_factor(day)
            # ---------------- open auction per DSP ----------------
            for dsp in DSPS:
                prof = DSP_PROFILE[dsp]
                sent = ad_requests * 0.92 * rng.normal(1.0, 0.02)
                if pid == "P04" and dsp == "DSP Bravo" and day >= d("2025-12-11"):
                    sent = min(sent, 500_000)  # flat cap: ~6 QPS
                    sent *= rng.normal(1.0, 0.003)

                bid_rate = prof["bid_rate"] * demand * rng.normal(1.0, 0.05)
                if pid == "P04" and dsp == "DSP Bravo":
                    bid_rate *= 2.5  # DSP Bravo is this sports publisher's biggest buyer
                # authorization failures: most DSPs filter unauthorized supply
                if pid in ("P02",) and day >= d("2025-12-12"):
                    bid_rate *= 0.12
                if pid in ("P10",) and day >= d("2025-12-11"):
                    bid_rate *= 0.15
                if pid == "P09" and dsp in ("DSP Alpha", "DSP Echo") and day >= d("2025-12-13"):
                    bid_rate *= 0.40
                bids = sent * bid_rate

                cpm = prof["cpm"] * pub_cpm_mult * (0.85 + 0.15 * demand) * rng.normal(1.0, 0.04)
                win_rate = win_rate_for_floor(floor, cpm) * rng.normal(1.0, 0.04)
                if pid == "P07" and dsp == "DSP Alpha" and day >= d("2025-12-14"):
                    win_rate *= 0.02
                wins = bids * win_rate
                impressions = wins * 0.96
                clearing_cpm = max(cpm, floor) * 0.92 if floor > cpm else cpm * 0.92
                revenue = impressions * clearing_cpm / 1000

                rows_funnel.append((day.isoformat(), pid, dsp, "OPEN",
                                    int(sent), int(bids), int(wins), int(impressions), round(revenue, 2)))

            # ---------------- PMP deals ----------------
            for deal_id, dpid, dsp, dfloor, dstart, dend in DEALS:
                if dpid != pid:
                    continue
                active = d(dstart) <= day <= d(dend)
                sent = ad_requests * 0.30 * rng.normal(1.0, 0.03)
                if not active:
                    rows_funnel.append((day.isoformat(), pid, dsp, deal_id, 0, 0, 0, 0, 0.0))
                    continue
                bids = sent * 0.35 * min(demand, 1.15) * rng.normal(1.0, 0.05)
                if pid == "P02" and day >= d("2025-12-12"):
                    bids *= 0.12
                if pid == "P10" and day >= d("2025-12-11"):
                    bids *= 0.15
                if pid == "P07" and dsp == "DSP Alpha" and day >= d("2025-12-14"):
                    bids *= 0.02
                wins = bids * 0.70 * rng.normal(1.0, 0.03)
                impressions = wins * 0.97
                deal_cpm = dfloor * 1.15 * rng.normal(1.0, 0.03)
                revenue = impressions * deal_cpm / 1000
                rows_funnel.append((day.isoformat(), pid, dsp, deal_id,
                                    int(sent), int(bids), int(wins), int(impressions), round(revenue, 2)))

    return rows_supply, rows_funnel


SCHEMA = """
CREATE TABLE ssp (name TEXT, domain TEXT, as_of_date TEXT);
CREATE TABLE publishers (
    publisher_id TEXT PRIMARY KEY, name TEXT, domain TEXT, vertical TEXT,
    seller_account_id TEXT, ads_txt_relationship TEXT, open_auction_floor_cpm REAL
);
CREATE TABLE dsps (dsp TEXT PRIMARY KEY);
CREATE TABLE deals (
    deal_id TEXT PRIMARY KEY, publisher_id TEXT, dsp TEXT, floor_cpm REAL,
    start_date TEXT, end_date TEXT, status TEXT
);
CREATE TABLE daily_supply (
    date TEXT, publisher_id TEXT, page_views INTEGER, ad_requests INTEGER
);
CREATE TABLE bid_funnel (
    date TEXT, publisher_id TEXT, dsp TEXT, deal_id TEXT,
    requests_sent INTEGER, bids INTEGER, wins INTEGER, impressions INTEGER, revenue REAL
);
CREATE TABLE change_log (date TEXT, publisher_id TEXT, change_type TEXT, detail TEXT);
CREATE INDEX idx_funnel ON bid_funnel (publisher_id, date);
CREATE INDEX idx_supply ON daily_supply (publisher_id, date);
"""


def seller_id(pid: str) -> str:
    """Account ID the publisher's ads.txt should list for Exchange Z.
    Reseller publishers list the intermediary's account (Lakeview Media Partners)."""
    rel = next(p[6] for p in PUBLISHERS if p[0] == pid)
    return "EZ-20011" if rel == "RESELLER" else f"EZ-{10000 + int(pid[1:])}"


def main():
    rows_supply, rows_funnel = build()
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    con.execute("INSERT INTO ssp VALUES (?,?,?)", (SSP_NAME, SSP_DOMAIN, AS_OF.isoformat()))
    rows_supply = [(out(r[0]), *r[1:]) for r in rows_supply]
    rows_funnel = [(out(r[0]), *r[1:]) for r in rows_funnel]
    con.executemany(
        "INSERT INTO publishers VALUES (?,?,?,?,?,?,?)",
        [(p[0], p[1], p[2], p[3], seller_id(p[0]), p[6], p[5]) for p in PUBLISHERS],
    )
    con.executemany("INSERT INTO dsps VALUES (?)", [(x,) for x in DSPS])
    con.executemany(
        "INSERT INTO deals VALUES (?,?,?,?,?,?,?)",
        [(*x[:4], out(x[4]), out(x[5]), "expired" if d(x[5]) < STORY_END else "active") for x in DEALS],
    )
    con.executemany("INSERT INTO daily_supply VALUES (?,?,?,?)", rows_supply)
    con.executemany("INSERT INTO bid_funnel VALUES (?,?,?,?,?,?,?,?,?)", rows_funnel)
    con.executemany("INSERT INTO change_log VALUES (?,?,?,?)", sorted((out(c[0]), *c[1:]) for c in CHANGE_LOG))
    con.commit()
    con.close()

    key = []
    for p in PUBLISHERS:
        sc = dict(SCENARIOS[p[0]])
        if sc["date"]:
            sc["date"] = out(sc["date"])
        sc["signature"] = sc["signature"].format(d1=out_label("2025-12-16"), d2=out_label("2025-12-18"))
        key.append({"publisher_id": p[0], "publisher": p[1], "domain": p[2], **sc})
    KEY_PATH.write_text(json.dumps(key, indent=2))
    print(f"Wrote {DB_PATH.name}: {len(rows_supply)} supply rows, {len(rows_funnel)} funnel rows")
    print(f"Wrote {KEY_PATH.name}: {len(key)} publishers, as of {AS_OF}")


if __name__ == "__main__":
    main()
