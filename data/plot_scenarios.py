"""Small-multiple chart to eyeball every planted scenario.

Each panel: one publisher's daily revenue (blue) vs the healthy-publisher median
(gray), both indexed to 100 = Nov 25 to Dec 8 average. Dashed line = planted date.
Run: python data/plot_scenarios.py  ->  data/scenario_check.png
"""

import json
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

HERE = Path(__file__).resolve().parent
PUB, MARKET, INK, MUTED, GRID = "#257de0", "#9a9a9a", "#1f1f1f", "#5c5c5c", "#e7e7e7"

con = sqlite3.connect(HERE / "ssp.db")
rev = pd.read_sql(
    "SELECT date, publisher_id, SUM(revenue) AS revenue FROM bid_funnel GROUP BY 1, 2",
    con, parse_dates=["date"],
).pivot(index="date", columns="publisher_id", values="revenue")
key = json.loads((HERE / "answer_key.json").read_text())

base = rev.loc["2025-11-25":"2025-12-08"].mean()
idx = rev / base * 100
market = idx[["P12", "P13", "P14", "P15"]].median(axis=1)

fig, axes = plt.subplots(5, 3, figsize=(13, 15), sharex=True, sharey=True)
for ax, k in zip(axes.flat, key):
    pid = k["publisher_id"]
    ax.plot(market.index, market, color=MARKET, lw=1.5, label="Healthy median")
    ax.plot(idx.index, idx[pid], color=PUB, lw=2, label="This publisher")
    if k["date"]:
        ax.axvline(pd.Timestamp(k["date"]), color=MUTED, lw=1, ls="--")
    ax.set_title(f"{pid}  {k['publisher']}\n{k['cause'].replace('_', ' ')}",
                 fontsize=9.5, color=INK, loc="left")
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#c2c2c2")
    ax.tick_params(colors=MUTED, labelsize=8)
    ax.xaxis.set_major_locator(mdates.MonthLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b"))
    ax.set_ylim(0, 160)

handles, labels = axes.flat[0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper right", frameon=False, fontsize=10)
fig.suptitle("Exchange Z: daily revenue by publisher (index, 100 = Nov 25 to Dec 8 avg)\n"
             "Dashed line = planted date. Synthetic data.", x=0.02, ha="left",
             fontsize=12, color=INK)
fig.tight_layout(rect=(0, 0, 1, 0.95))
fig.savefig(HERE / "scenario_check.png", dpi=110)
print("Wrote scenario_check.png")
