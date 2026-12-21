"""Stage A of the website data: market context and XBRL history for each company (no panel needed)."""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import yfinance as yf

from earnings_agent import market, sec
from earnings_agent.prices import benchmark_for
from earnings_agent.xbrl import FactStore

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
T = sorted(pd.read_csv("data/events.csv").ticker.unique())


def fundamentals(t):
    cik = sec.ticker_to_cik(t)
    info = sec.company_info(cik)
    st = FactStore.load(cik)
    rows = []
    for e in st.quarter_ends()[-12:]:
        def v(n):
            f = st.quarter(n, e)
            return None if f is None else f.value
        rev, oi = v("revenue"), v("operating_income")
        rows.append({"quarter": f"{e:%Y-%m-%d}", "revenue": rev, "eps": v("eps_diluted"), "net_income": v("net_income"),
                     "op_margin": (oi / rev) if rev and oi is not None else None})
    return {"cik": cik, "company": info["name"], "sic": info.get("sic"), "sector": info["sic_description"], "quarters": rows}


def one(t):
    for attempt in range(3):
        try:
            y = yf.Ticker(t)
            spot = market._num(y.fast_info["lastPrice"])
            ne = market.next_earnings(y)
            d = {"ticker": t, "spot": spot, "next": ne, "analysts": market.analysts(y), "surprises": market.surprises(y),
                 "implied": market.implied_move(y, spot, ne.get("date")), **fundamentals(t)}
            d["benchmark"] = benchmark_for(d["sic"]) if d.get("sic") else "SPY"
            (OUT / f"{t}.json").write_text(json.dumps(d, default=str))
            return t, "ok"
        except Exception as e:
            err = e; time.sleep(3)
    # Keep the previous day's file if Yahoo fails today.
    return t, ("stale" if (OUT / f"{t}.json").exists() else f"ERR {err}")


with ThreadPoolExecutor(4) as ex:
    res = list(ex.map(one, T))
print([r for r in res if r[1] != "ok"])
meta = [json.loads((OUT / f"{t}.json").read_text()) for t, s in res if s in ("ok", "stale")]
etfs = sorted({m["benchmark"] for m in meta} | {"SPY"})
px = market.prices(T + etfs, "2024-12-01")
px.index = px.index.strftime("%Y-%m-%d")
px.round(4).to_json(OUT / "_prices.json", orient="split")
print(len(meta), "companies;", px.shape, "prices; ETFs", etfs)
