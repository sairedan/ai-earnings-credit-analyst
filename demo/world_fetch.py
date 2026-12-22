"""Earnings dates, EPS and consensus for the world universe (Yahoo Finance), one JSON per ticker.

    python demo/world_fetch.py universe/world.csv data/cache/edates [max_age_days] [raw_dir]

With a raw_dir (site_world.py output), a company is also refreshed when its next results date
is between 3 days ago and tomorrow, so a new publication enters the panel the next morning.
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd
import yfinance as yf

u = pd.read_csv(sys.argv[1])
out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
max_age = float(sys.argv[3]) if len(sys.argv) > 3 else 1e9
raw = Path(sys.argv[4]) if len(sys.argv) > 4 else None
today = pd.Timestamp.today().normalize()


def due(t):
    if raw is None or not (raw / f"{t}.json").exists():
        return False
    nxt = (json.loads((raw / f"{t}.json").read_text()).get("next") or {}).get("date")
    return nxt is not None and -3 <= (today - pd.Timestamp(nxt[:10])).days <= 3
ok = fail = 0
for t in u["ticker"]:
    f = out / f"{t}.json"
    if f.exists() and not due(t):
        d = json.loads(f.read_text())
        # Age from the stored timestamp: file times are reset when the state is checked out.
        at = d.get("fetched", 0) if isinstance(d, dict) else f.stat().st_mtime
        if time.time() - at < max_age * 86400:
            continue
    for attempt in range(3):
        try:
            d = yf.Ticker(t).get_earnings_dates(limit=100)
            rows = [] if d is None else [
                {"when": ts.isoformat(), "est": None if pd.isna(r["EPS Estimate"]) else float(r["EPS Estimate"]),
                 "eps": None if pd.isna(r["Reported EPS"]) else float(r["Reported EPS"])}
                for ts, r in d.iterrows()]
            f.write_text(json.dumps({"fetched": time.time(), "rows": rows}))
            ok += 1
            break
        except Exception as e:  # noqa: BLE001
            if "No earnings dates found" in str(e):  # Yahoo has none: remember it, retry next week
                f.write_text(json.dumps({"fetched": time.time(), "rows": []}))
                break
            if attempt == 2:
                fail += 1
                print("fail", t, repr(e)[:100], flush=True)
            time.sleep(5 * (attempt + 1))
    time.sleep(0.3)
print(ok, "fetched,", fail, "failed")
