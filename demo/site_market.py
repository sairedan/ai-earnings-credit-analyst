"""Stage A of the website data: market context and XBRL history for each company.

With ~1,300 companies, a company's Yahoo details are refreshed only when they are missing,
older than 5 days, or its results are near (published in the last 4 days or due in the next
15). Prices are downloaded for everyone in one batch every day.
"""
import json, sys, time
from datetime import date, datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import yfinance as yf

from earnings_agent import config, market, sec
from earnings_agent.prices import benchmark_for
from earnings_agent.xbrl import FactStore

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(Path(__file__).parent))
from site_common import site_universe  # noqa: E402
from yahoo_keep import keep  # noqa: E402

U = site_universe(pd.read_csv("data/events.csv", usecols=["ticker", "cik", "accession", "filed"]))
CIK = dict(zip(U.ticker, U.cik))
LAST = pd.read_csv("data/events.csv", usecols=["ticker", "filed"]).assign(
    f=lambda d: pd.to_datetime(d.filed, utc=True)).groupby("ticker").f.max()
_ev = pd.read_csv("data/events.csv", usecols=["ticker", "filed", "quarter_end"])
QUARTER = _ev.assign(f=pd.to_datetime(_ev["filed"], utc=True)).sort_values("f").groupby("ticker").tail(1).set_index("ticker")["quarter_end"].to_dict()


def stale(t: str) -> bool:
    f = OUT / f"{t}.json"
    if not f.exists():
        return True
    d = json.loads(f.read_text())
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(d.get("fetched", "2000-01-01T00:00:00+00:00"))).days
    nxt = (d.get("next") or {}).get("date")
    soon = nxt is not None and -1 <= (date.fromisoformat(nxt) - date.today()).days <= 15
    just = t in LAST and (pd.Timestamp.now(tz="UTC") - LAST[t]).days <= 4
    # The accounts of the latest release are in, but the charts stop a quarter earlier.
    shown = (d.get("quarters") or [{}])[-1].get("quarter")
    if shown and pd.notna(QUARTER.get(t)) and (pd.Timestamp(QUARTER[t]) - pd.Timestamp(shown)).days > 20:
        return True
    return age >= 5 or soon or just or d.get("schema") != 3 or not (d.get("analysts") or {}).get("n")


T = sorted(U.ticker)
TODO = [t for t in T if stale(t)]
print(len(T), "companies,", len(TODO), "to refresh")


def fundamentals(t):
    cik = int(CIK[t])
    info = sec.company_info(cik)
    st = FactStore.load(cik, t)
    rows = []
    for e in st.quarter_ends()[-12:]:
        def v(n):
            f = st.quarter(n, e)
            return None if f is None else f.value
        rev, oi = v("revenue"), v("operating_income")
        rows.append({"quarter": f"{e:%Y-%m-%d}", "revenue": rev, "eps": v("eps_diluted"), "net_income": v("net_income"),
                     "op_margin": (oi / rev) if rev and oi is not None else None})
    assets, equity = None, None
    ends = st.quarter_ends()
    if ends:
        a, b = st.instant("total_assets", ends[-1]), st.instant("equity", ends[-1])
        assets, equity = a and a.value, b and b.value
    return {"equity_to_assets": equity / assets if assets and equity is not None else None,
            "ffo_ttm": ffo(st, ends[-1]) if ends and str(info.get("sic")) == "6798" else None,
            "cik": cik, "company": info["name"], "sic": info.get("sic"), "sector": info["sic_description"], "quarters": rows}


def ffo(st, end):
    """Approximate funds from operations of a property trust: net income plus depreciation."""
    ni, da = st.ttm("net_income", end), st.ttm("d_and_a", end)
    return None if ni is None or da is None else ni + da


def one(t):
    for attempt in range(3):
        try:
            y = yf.Ticker(config.yahoo_symbol(t))
            spot = market._num(y.fast_info["lastPrice"])
            ne = market.next_earnings(y)
            d = {"ticker": t, "schema": 3, "fetched": datetime.now(timezone.utc).isoformat(), "spot": spot, "next": ne, "analysts": market.analysts(y), "surprises": market.surprises(y),
                 "implied": market.implied_move(y, spot, ne.get("date")), **fundamentals(t)}
            f = OUT / f"{t}.json"
            if f.exists():
                d = keep(d, json.loads(f.read_text()))
            d["benchmark"] = benchmark_for(d.get("sic"), t)
            (OUT / f"{t}.json").write_text(json.dumps(d, default=str))
            return t, "ok"
        except Exception as e:
            err = e; time.sleep(3)
    # Keep the previous day's file if Yahoo fails today.
    return t, ("stale" if (OUT / f"{t}.json").exists() else f"ERR {err}")


def has_analysts(t):
    f = OUT / f"{t}.json"
    return f.exists() and bool((json.loads(f.read_text()).get("analysts") or {}).get("n"))


with ThreadPoolExecutor(4) as ex:
    res = list(ex.map(one, TODO))
# Companies still without ratings may have been throttled: ask again slowly, after a pause.
for pause in (180, 600):
    bad = [t for t in TODO if not has_analysts(t)]
    if len(bad) < 40:  # a few dozen companies are simply not covered
        break
    print(len(bad), "without analyst ratings, retrying in", pause, "s", flush=True)
    time.sleep(pause)
    for t in bad:
        one(t)
        time.sleep(1)
print("failed:", [r for r in res if r[1] not in ("ok", "stale")][:20])
meta = [json.loads((OUT / f"{t}.json").read_text()) for t in T if (OUT / f"{t}.json").exists()]
etfs = sorted({m["benchmark"] for m in meta} | {"SPY"})
px = market.prices(T + etfs, "2024-12-01")
px.index = px.index.strftime("%Y-%m-%d")
px.round(4).to_json(OUT / "_prices.json", orient="split")
print(len(meta), "companies;", px.shape, "prices; ETFs", etfs)
