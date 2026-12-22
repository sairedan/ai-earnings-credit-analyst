"""Universes beyond the S&P 500 and the $2-12 bn mid caps.

    python demo/make_world.py

  universe/us_large.csv   US companies over $12 bn that are not in the S&P 500 (e.g. CRDO)
                          and file 10-Q / 8-K: they get the full pipeline (text + XBRL).
  universe/world.csv      Companies with no 8-K: foreign issuers listed in the US (6-K / 20-F
                          filers such as NBIS, BABA, TM) and the largest stocks of Paris, Tokyo,
                          Seoul, Hong Kong, Shanghai/Shenzhen and Johannesburg. They get the
                          "surprise vs consensus" score built from Yahoo Finance data.
Being today's lists, both carry survivorship bias (stated on the site).
"""
import json
import time

import pandas as pd
import yfinance as yf
from yfinance import EquityQuery as Q

from earnings_agent import sec

# CAC 40 members and recent entrants/leavers (2024-2026): the list is kept broad on purpose.
CAC40 = ["AC.PA", "AI.PA", "AIR.PA", "MT.AS", "CS.PA", "BNP.PA", "EN.PA", "BVI.PA", "CAP.PA", "CA.PA",
         "ACA.PA", "BN.PA", "DSY.PA", "EDEN.PA", "FGR.PA", "ENGI.PA", "EL.PA", "ENX.PA", "ERF.PA", "RMS.PA",
         "KER.PA", "OR.PA", "LR.PA", "MC.PA", "ML.PA", "ORA.PA", "RI.PA", "PUB.PA", "RNO.PA", "SAF.PA",
         "SGO.PA", "SAN.PA", "SU.PA", "GLE.PA", "STLAP.PA", "STMPA.PA", "TEP.PA", "HO.PA", "TTE.PA",
         "URW.PA", "VIE.PA", "DG.PA", "VIV.PA", "AM.PA"]
MARKETS = [  # (Yahoo region, label, how many, local index for abnormal returns)
    ("jp", "Japon", 150, "^N225"), ("kr", "Corée du Sud", 60, "^KS11"), ("hk", "Hong Kong", 80, "^HSI"),
    ("cn", "Chine", 100, "000300.SS"), ("za", "Afrique du Sud", 40, "^J203.JO"),
]
INDEX = {"France": "^FCHI", **{m[1]: m[3] for m in MARKETS}, "Étrangers cotés aux US": "SPY"}


def screen(q, n):
    out, off = [], 0
    while len(out) < n:
        r = yf.screen(q, sortField="intradaymarketcap", sortAsc=False, size=min(250, n * 2), offset=off)
        out += [x for x in r["quotes"] if x.get("quoteType") == "EQUITY"]
        off += 250
        if off >= r.get("total", 0) or not r["quotes"] or off > 2000:
            break
        time.sleep(1)
    return out


def row(x, market):
    return {"ticker": x["symbol"], "company": x.get("longName") or x.get("shortName"), "market": market,
            "currency": x.get("currency"), "exchange": x.get("exchange"), "market_cap": x.get("marketCap"),
            "index": INDEX[market]}


rows = []
# France: the CAC 40 list, quotes fetched one by one.
for t in CAC40:
    try:
        i = yf.Ticker(t).info
        if i.get("quoteType") == "EQUITY":
            rows.append(row({"symbol": t, **i}, "France"))
    except Exception as e:  # noqa: BLE001
        print("skip", t, e)
for reg, label, n, _ in MARKETS:
    qs = screen(Q("and", [Q("eq", ["region", reg]), Q("gt", ["intradaymarketcap", 1e9])]), n * 3)
    seen, kept = set(), []
    for x in qs:
        name = (x.get("longName") or x.get("shortName") or "").lower()
        sym = x["symbol"]
        # One line per company: drop preferred shares (Korea: code ending in 5) and dual listings.
        if reg == "kr" and sym.split(".")[0][-1] != "0":
            continue
        if name in seen:
            continue
        seen.add(name)
        kept.append(row(x, label))
        if len(kept) >= n:
            break
    rows += kept
    print(label, len(kept))

# US-listed companies over $2 bn, split by what they file with the SEC.
ct = json.loads(sec._get("https://www.sec.gov/files/company_tickers.json"))
cik = {r["ticker"].upper(): int(r["cik_str"]) for r in ct.values()}
sp = pd.read_csv("universe/sp500.csv")
mid = pd.read_csv("universe/midcaps.csv")
taken = set(sp.ticker.str.upper()) | set(mid.ticker.str.upper()) | set(sp.cik) | set(mid.cik)
us = screen(Q("and", [Q("eq", ["region", "us"]), Q("gt", ["intradaymarketcap", 2e9]),
                      Q("is-in", ["exchange", "NMS", "NYQ", "NGM", "NCM", "ASE"])]), 2100)
large, foreign = [], []
for x in us:
    t = x["symbol"].upper()
    c = cik.get(t)
    if not c or t in taken or c in taken:
        continue
    try:
        s = json.loads(sec._get(f"https://data.sec.gov/submissions/CIK{c:010d}.json"))
    except Exception:  # noqa: BLE001
        continue
    forms = set(s["filings"]["recent"]["form"][:200])
    if "10-Q" in forms or "10-K" in forms:
        if (x.get("marketCap") or 0) >= 1.2e10:
            large.append({"ticker": t, "cik": c, "start": "2015-01-01", "end": None,
                          "company": x.get("longName") or x.get("shortName"), "market_cap": x.get("marketCap")})
    elif "6-K" in forms or "20-F" in forms or "40-F" in forms:
        foreign.append({**row(x, "Étrangers cotés aux US"), "cik": c})
    taken.add(c)
pd.DataFrame(large).to_csv("universe/us_large.csv", index=False)
w = pd.DataFrame(rows + foreign).drop_duplicates("ticker")
w.to_csv("universe/world.csv", index=False)
print(len(large), "US large caps outside the S&P 500;", len(foreign), "foreign issuers listed in the US;",
      len(w), "world rows")
print(w.groupby("market").size())
