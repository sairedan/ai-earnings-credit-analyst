"""Stage A for the world universe (no 8-K): Yahoo details per company and local prices.

    python demo/site_world.py site_data/raw universe/world.csv

Writes RAW/<ticker>.json with "kind": "world" and RAW/_prices_world.json. Like site_market.py,
a company is refreshed only when its file is missing, 5+ days old, or its results are near.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).parent))
from yahoo_keep import keep  # noqa: E402

from earnings_agent import market

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
U = pd.read_csv(sys.argv[2])


def stale(t):
    f = OUT / f"{t}.json"
    if not f.exists():
        return True
    d = json.loads(f.read_text())
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(d.get("fetched", "2000-01-01T00:00:00+00:00"))).days
    nxt = (d.get("next") or {}).get("date")
    soon = nxt is not None and -4 <= (date.fromisoformat(nxt) - date.today()).days <= 15
    # fin_currency empty: the company profile never came through, so ask again.
    return age >= 5 or soon or not d.get("fin_currency") or "multiples" not in d or "balance" not in d \
        or d.get("sector") == "Autre" or (not d.get("quarters") and d.get("market") == "Étrangers cotés aux US")


SECTORS = {"Technology": "Technologie", "Financial Services": "Finance", "Healthcare": "Santé",
           "Consumer Cyclical": "Consommation cyclique", "Consumer Defensive": "Consommation de base",
           "Industrials": "Industrie", "Basic Materials": "Matériaux", "Energy": "Énergie", "Utilities": "Services publics",
           "Real Estate": "Immobilier", "Communication Services": "Communication"}


def quarters(y):
    try:
        q = y.quarterly_income_stmt
    except Exception:  # noqa: BLE001
        return []
    if q is None or q.empty:
        return []
    def get(names, c):
        for n in names:
            if n in q.index and pd.notna(q.at[n, c]):
                return float(q.at[n, c])
        return None
    rows = []
    for c in sorted(q.columns)[-12:]:
        rev = get(["Total Revenue", "Operating Revenue"], c)
        oi = get(["Operating Income", "Total Operating Income As Reported"], c)
        rows.append({"quarter": f"{pd.Timestamp(c):%Y-%m-%d}", "revenue": rev, "eps": get(["Diluted EPS", "Basic EPS"], c),
                     "net_income": get(["Net Income", "Net Income Common Stockholders"], c),
                     "op_margin": (oi / rev) if rev and oi is not None else None})
    return rows


def balance(y, info):
    """Debt and cash of the latest balance sheet, in the accounts' currency. Yahoo counts leases
    in the debt, so they are given apart."""
    try:
        b = y.quarterly_balance_sheet
    except Exception:  # noqa: BLE001
        return {}
    if b is None or b.empty or "Total Debt" not in b.index:
        return {}
    def get(name, c):
        return float(b.at[name, c]) if name in b.index and pd.notna(b.at[name, c]) else None
    cols = [c for c in sorted(b.columns, reverse=True) if get("Total Debt", c) is not None]
    if not cols:
        return {}
    c = cols[0]
    prior = [p for p in cols if 330 <= (c - p).days <= 400]
    cash = get("Cash Cash Equivalents And Short Term Investments", c) or get("Cash And Cash Equivalents", c)
    return {"end": f"{c:%Y-%m-%d}", "debt": get("Total Debt", c), "leases": get("Capital Lease Obligations", c), "cash": cash,
            "due_12m": get("Current Debt", c), "ebitda": market._num(info.get("ebitda")),
            "prior": get("Total Debt", prior[0]) if prior else None, "prior_end": f"{prior[0]:%Y-%m-%d}" if prior else None}


def one(r):
    t = r.ticker
    for attempt in range(3):
        try:
            y = yf.Ticker(t)
            info = y.info or {}
            # A rate-limited Yahoo answers with an empty profile instead of an error: saving it
            # would publish a page without consensus, sector or currency.
            if not info.get("quoteType") or not (info.get("longName") or info.get("shortName")):
                raise RuntimeError("empty profile")
            spot = market._num(y.fast_info["lastPrice"])
            ne = market.next_earnings(y)
            us = r.market == "Étrangers cotés aux US"
            consensus = market.analysts(y)
            if info.get("numberOfAnalystOpinions") and not consensus.get("counts"):
                raise RuntimeError("analyst ratings missing")
            d = {"ticker": t, "kind": "world", "fetched": datetime.now(timezone.utc).isoformat(), "spot": spot,
                 "company": info.get("longName") or info.get("shortName") or r.company, "market": r.market,
                 "currency": info.get("currency") or r.currency, "sector": SECTORS.get(info.get("sector"), info.get("sector") or "Autre"),
                 "industry": info.get("industry"), "country": info.get("country"), "benchmark": r.index,
                 "market_cap": info.get("marketCap"), "fin_currency": info.get("financialCurrency"), "next": ne, "analysts": consensus,
                 "surprises": market.surprises(y), "quarters": quarters(y), "balance": balance(y, info),
                 "implied": market.implied_move(y, spot, ne.get("date")) if us else None,
                 "multiples": market.multiples(info)}
            if (OUT / f"{t}.json").exists():
                d = keep(d, json.loads((OUT / f"{t}.json").read_text()))
            (OUT / f"{t}.json").write_text(json.dumps(d, default=str))
            return t, "ok"
        except Exception as e:  # noqa: BLE001
            err = e
            time.sleep(4 * (attempt + 1))
    return t, ("stale" if (OUT / f"{t}.json").exists() else f"ERR {err!r}"[:120])


todo = [r for r in U.itertuples() if stale(r.ticker)]
print(len(U), "companies,", len(todo), "to refresh", flush=True)
with ThreadPoolExecutor(2) as ex:
    res = list(ex.map(one, todo))
# Yahoo rate-limits a long run: ask again for whatever is missing, one at a time, after a pause.
by = {r.ticker: r for r in todo}
for pause in (120, 300, 600):
    bad = [t for t, status in res if status != "ok"]
    if not bad:
        break
    print(len(bad), "not refreshed, retrying in", pause, "s", flush=True)
    time.sleep(pause)
    again = []
    for t in bad:
        again.append(one(by[t]))
        time.sleep(1)
    res = [x for x in res if x[1] == "ok"] + again
print("failed:", [x for x in res if x[1] not in ("ok", "stale")][:20])
syms = sorted(set(U.ticker) | set(U["index"]) | {"SPY"})
px = market.prices(syms, "2024-12-01")
px.index = px.index.strftime("%Y-%m-%d")
px.round(4).to_json(OUT / "_prices_world.json", orient="split")
print(px.shape, "world prices")
