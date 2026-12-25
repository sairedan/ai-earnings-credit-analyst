"""Industry, size, valuation ratios and Yahoo's quarterly revenue for the US companies, asked
slowly and on their own so that they never crowd out the daily data (analysts, dates).

    python demo/site_profiles.py site_data/raw [minutes]

A company is asked again after 14 days, or 3 when Yahoo lacks its latest quarter. What is not reached today is reached at the next update.
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import yfinance as yf

sys.path.insert(0, str(Path(__file__).parent))
from yahoo_keep import PROFILE, keep  # noqa: E402

from earnings_agent import config, market

RAW = Path(sys.argv[1])
BUDGET = 60 * float(sys.argv[2] if len(sys.argv) > 2 else 45)


def due(f: Path) -> bool:
    d = json.loads(f.read_text())
    if d.get("kind") == "world":
        return False
    stamp = d.get("profile_date")
    if not d.get("profile_ok") or not stamp or "y_debt" not in d or "y_ttm" not in d:
        return True
    age = (date.today() - date.fromisoformat(stamp)).days
    # Yahoo adds a new quarter some days after the release: ask more often until it is there.
    shown, known = (d.get("quarters") or [{}])[-1].get("quarter"), max(d["y_debt"], default="")
    late = shown and (date.fromisoformat(shown) - date.fromisoformat(known or "2000-01-01")).days > 20
    return age >= 14 or (late and age >= 3)


todo = [f for f in sorted(RAW.glob("*.json")) if not f.name.startswith("_") and due(f)]
print(len(todo), "profiles to fetch", flush=True)
start, done, failures = time.time(), 0, 0
for f in todo:
    if time.time() - start > BUDGET:
        break
    d = json.loads(f.read_text())
    try:
        p = market.profile(yf.Ticker(config.yahoo_symbol(d["ticker"])))
    except Exception:  # noqa: BLE001
        p = {"profile_ok": False}
    if p.get("profile_ok"):
        p["profile_date"] = date.today().isoformat()
        d.update(keep(p, d, PROFILE))
        f.write_text(json.dumps(d, default=str))
        done, failures = done + 1, 0
        time.sleep(0.5)
    else:
        failures += 1
        time.sleep(2)
        if failures >= 12:  # throttled: wait it out rather than burn through the list
            print("throttled, pausing", flush=True)
            time.sleep(300)
            failures = 0
print(done, "profiles fetched,", len(todo) - done, "left")
