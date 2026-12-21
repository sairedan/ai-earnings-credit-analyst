"""S&P 500 members since 2015, with their SEC CIKs, including companies that left the index.

Membership dates: github.com/fja05680/sp500 (sp500_ticker_start_end.csv). Tickers of companies
that left are often reused by others, so each candidate CIK (current owner of the ticker, plus
EDGAR company-name search hits) must have filed earnings 8-Ks while it was in the index.

    python demo/make_universe.py sp500_ticker_start_end.csv universe/sp500.csv
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import pandas as pd

from earnings_agent import sec

src, out = sys.argv[1], sys.argv[2]
d = pd.read_csv(src, parse_dates=["start_date", "end_date"])
d = d[d["end_date"].isna() | (d["end_date"] >= "2015-01-01")].copy()
ct = json.loads(sec._get("https://www.sec.gov/files/company_tickers.json"))
by_ticker = {r["ticker"].upper().replace("-", "."): int(r["cik_str"]) for r in ct.values()}


def search(name: str) -> list[int]:
    q = re.sub(r"(?i)\b(inc|corp|corporation|co|company|plc|ltd|limited|the|group|holdings?)\b\.?|[^\w ]", " ", name or "")
    q = " ".join(q.split()[:3])
    if not q:
        return []
    try:
        raw = sec._get("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&company="
                       f"{quote(q)}&type=8-K&dateb=&owner=include&count=10&output=atom").decode("utf8", "ignore")
    except Exception:
        return []
    return [int(c) for c in dict.fromkeys(re.findall(r"<cik>(\d+)</cik>", raw))][:6]


def n_releases(cik: int, lo, hi) -> int:
    try:
        f = sec.earnings_8k_filings(cik)
    except Exception:
        return 0
    lo = pd.Timestamp(lo, tz="America/New_York")
    hi = pd.Timestamp(hi, tz="America/New_York") if pd.notna(hi) else pd.Timestamp.now(tz="America/New_York")
    return int(((f["filed"] >= lo) & (f["filed"] <= hi)).sum())


def resolve(r):
    t = r.ticker.upper().replace("-", ".")
    lo = max(r.start_date, pd.Timestamp("2015-01-01"))
    cands = [by_ticker[t]] if t in by_ticker else []
    if pd.isna(r.end_date) and cands:  # still in the index: the current owner of the ticker
        return t, cands[0], "current"
    best = max(((n_releases(c, lo, r.end_date), c) for c in cands), default=(0, 0))
    if best[0] < 2:
        found = [c for c in search(r.company) if c not in cands]
        best = max([best, *((n_releases(c, lo, r.end_date), c) for c in found)])
    return t, (best[1] if best[0] >= 2 and best[1] else None), ("departed" if best[0] >= 2 else "not found")


with ThreadPoolExecutor(4) as ex:
    res = list(ex.map(resolve, d.itertuples()))
d["cik"] = [c for _, c, _ in res]
d["status"] = [s for _, _, s in res]
u = d.assign(start=d.start_date.dt.strftime("%Y-%m-%d"), end=d.end_date.dt.strftime("%Y-%m-%d"))
u = u[u.cik.notna()][["ticker", "cik", "start", "end", "company"]]
u["cik"] = u.cik.astype(int)
u.to_csv(out, index=False)
print(d.status.value_counts().to_string())
print(d[d.status == "not found"][["ticker", "company", "end_date"]].head(30).to_string())
