"""Share splits of every company in the panel, from Yahoo, saved to universe/splits.csv.

    python demo/fetch_splits.py data/events.csv

XBRL keeps each earnings-per-share figure in the share count of the day it was filed, so a split
makes a later quarter look like a collapse (Netflix, 10 for 1: -85 % instead of +47 %).
Spin-off price adjustments are also listed as "splits" by Yahoo; they do not change the share
count, so only whole or half ratios are kept.
"""
import sys
import time
from pathlib import Path

import pandas as pd
import yfinance as yf

from earnings_agent import config

OUT = Path("universe/splits.csv")


def is_split(r: float) -> bool:
    r = r if r >= 1 else 1 / r
    return r >= 1.2 and (abs(r * 2 - round(r * 2)) < 0.002 or abs(r - 1.25) < 0.002 or abs(r * 3 - 4) < 0.006)


tickers = sorted(pd.read_csv(sys.argv[1], usecols=["ticker"]).ticker.unique())
rows, seen = [], set()
for attempt in range(3):
    todo = [t for t in tickers if t not in seen]
    for i in range(0, len(todo), 100):
        batch = todo[i:i + 100]
        syms = [config.yahoo_symbol(t) for t in batch]
        px = yf.download(syms, start="2007-01-01", interval="1d", actions=True, progress=False, threads=attempt == 0, auto_adjust=False)
        for t, s in zip(batch, syms):
            if ("Close", s) not in px or not px[("Close", s)].notna().any():
                continue
            seen.add(t)
            sp = px[("Stock Splits", s)] if ("Stock Splits", s) in px else pd.Series(dtype=float)
            rows += [(t, f"{d:%Y-%m-%d}", float(v)) for d, v in sp[sp.fillna(0) > 0].items() if is_split(float(v))]
    print(len(seen), "of", len(tickers), "answered", flush=True)
    time.sleep(30)
old = pd.read_csv(OUT) if OUT.exists() else pd.DataFrame(columns=["ticker", "date", "ratio"])
new = pd.DataFrame(rows, columns=["ticker", "date", "ratio"])
# A company Yahoo did not answer for keeps what was known.
out = pd.concat([old[~old.ticker.isin(seen)], new]).sort_values(["ticker", "date"])
out.to_csv(OUT, index=False)
print(len(out), "splits,", out.ticker.nunique(), "companies")
