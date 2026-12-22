"""Event panel for the world universe: one row per quarterly (or half-yearly) result with a
consensus, and the 2-day reaction of the stock net of its local index.

    python demo/world_panel.py universe/world.csv data/cache/edates data/world_events.csv data/world_prices.csv

Timing: Yahoo gives the announcement day, not always the hour, and Asian firms often publish
after the close. The reaction therefore runs from the close of the session before the
announcement day to the close of the session after it (3 sessions), which covers both cases.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from earnings_agent import market

U, CACHE, OUT, PX = sys.argv[1], Path(sys.argv[2]), sys.argv[3], sys.argv[4]
u = pd.read_csv(U)
TZ = {"Japon": "Asia/Tokyo", "Corée du Sud": "Asia/Seoul", "Hong Kong": "Asia/Hong_Kong", "Chine": "Asia/Shanghai",
      "France": "Europe/Paris", "Afrique du Sud": "Africa/Johannesburg"}
syms = sorted(set(u["ticker"]) | set(u["index"]))
if Path(PX).exists() and (pd.Timestamp.now() - pd.Timestamp(Path(PX).stat().st_mtime, unit="s")).days < 1:
    px = pd.read_csv(PX, index_col=0, parse_dates=True)
else:
    px = market.prices(syms, "2005-01-01", retries=4, pause=60)
    px.to_csv(PX)
px.index = pd.to_datetime(px.index).tz_localize(None)

rows = []
for r in u.itertuples():
    f = CACHE / f"{r.ticker}.json"
    if not f.exists() or r.ticker not in px:
        continue
    s, ix = px[r.ticker].dropna(), px[r.index].dropna() if r.index in px else None
    if len(s) < 60:
        continue
    raw = json.loads(f.read_text())
    hist = pd.DataFrame(raw["rows"] if isinstance(raw, dict) else raw)
    if hist.empty:
        continue
    hist["raw"] = hist["when"]
    hist["when"] = pd.to_datetime(hist["when"], utc=True)
    hist = hist.dropna(subset=["eps", "est"]).sort_values("when")
    for h in hist.itertuples():
        # Local calendar date on the exchange (Yahoo stamps times in New York time).
        day = pd.Timestamp(h.when.tz_convert(TZ.get(r.market, "America/New_York")).date())
        before = s.index[s.index < day]
        after = s.index[s.index >= day]
        if not len(before) or len(after) < 2:
            continue
        b, e = before[-1], after[1]
        ret = s[e] / s[b] - 1
        bench = ix[ix.index <= e].iloc[-1] / ix[ix.index <= b].iloc[-1] - 1 if ix is not None and len(ix[ix.index <= b]) else np.nan
        rows.append({"ticker": r.ticker, "market": r.market, "when": h.when.isoformat(), "day": f"{day:%Y-%m-%d}",
                     "eps": h.eps, "est": h.est, "price": s[b], "ret": ret, "car": ret - bench})
ev = pd.DataFrame(rows)
# A company whose prices could not be downloaded today keeps yesterday's events.
if Path(OUT).exists():
    old = pd.read_csv(OUT)
    lost = old[~old["ticker"].isin(ev["ticker"]) & old["ticker"].isin(u["ticker"]) & ~old["ticker"].isin(px.columns)]
    if len(lost):
        print("prices missing, previous events kept for", lost["ticker"].nunique(), "firms")
        ev = pd.concat([ev, lost], ignore_index=True)
# Surprise vs consensus, two ways: scaled by the share price (comparable across firms and
# currencies), and by the firm's own past surprises (a consensus SUE, past quarters only).
ev["surprise_px"] = (ev["eps"] - ev["est"]) / ev["price"]
ev = ev.sort_values(["ticker", "when"])
g = ev.groupby("ticker")["surprise_px"]
ev["surprise_sue"] = ev["surprise_px"] / g.transform(lambda x: x.shift(1).rolling(8, min_periods=4).std())
ev["surprise_sue"] = ev["surprise_sue"].replace([np.inf, -np.inf], np.nan)
# Some ADRs report EPS in their home currency (KB in won) while the price is in dollars: a quarterly
# EPS above 15% of the share price is not plausible, so the surprise in % of price is dropped for
# those firms. The surprise against their own past surprises does not depend on the unit.
ratio = (ev["eps"].abs() / ev["price"]).groupby(ev["ticker"]).transform("median")
ev["eps_foreign"] = ratio > 0.15
ev.loc[ev["eps_foreign"], "surprise_px"] = np.nan
ev["beat"] = np.sign(ev["eps"] - ev["est"])
ev.to_csv(OUT, index=False)
print(len(ev), "events,", ev.ticker.nunique(), "firms;", ev.groupby("market").size().to_dict())
