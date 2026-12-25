"""US mid caps today (market cap $2-12 bn, NYSE/Nasdaq, filing with the SEC), excluding the
S&P 500 universe. Close in spirit to the S&P MidCap 400, for which no free member history
exists; being today's list, it carries survivorship bias (stated in the README).

    python demo/make_midcaps.py universe/sp500.csv universe/midcaps.csv
"""
import json
import sys
import time

import pandas as pd
import yfinance as yf
from yfinance import EquityQuery

from earnings_agent import sec

sp, out = sys.argv[1], sys.argv[2]
q = EquityQuery("and", [EquityQuery("eq", ["region", "us"]), EquityQuery("btwn", ["intradaymarketcap", 2e9, 1.2e10]),
                        EquityQuery("is-in", ["exchange", "NMS", "NGM", "NCM", "NYQ", "ASE"])])
quotes, off = [], 0
while True:
    r = yf.screen(q, sortField="intradaymarketcap", sortAsc=False, size=250, offset=off)
    quotes += r["quotes"]
    off += 250
    if off >= r.get("total", 0) or not r["quotes"]:
        break
    time.sleep(1)
ct = json.loads(sec._get("https://www.sec.gov/files/company_tickers.json"))
by_ticker = {r["ticker"].upper(): int(r["cik_str"]) for r in ct.values()}
spu = pd.read_csv(sp)
spu = spu[spu.end.isna()]  # a former member (Trade Desk, Corteva) is a candidate again
taken = set(spu.cik) | set(spu.ticker.str.upper())
rows = [{"ticker": x["symbol"], "cik": by_ticker.get(x["symbol"].upper()), "start": "2015-01-01", "end": None,
         "company": x.get("longName") or x.get("shortName"), "market_cap": x.get("marketCap")}
        for x in quotes if x.get("quoteType") == "EQUITY"]
u = pd.DataFrame(rows).dropna(subset=["cik"])
u["cik"] = u.cik.astype(int)
u = u[~u.cik.isin(taken) & ~u.ticker.str.upper().isin(taken)].drop_duplicates("cik")
u.to_csv(out, index=False)
print(len(quotes), "screened,", len(u), "mid caps kept")
