"""Adds new earnings releases to data/events.csv and refreshes the returns of recent ones.

Rebuilds only the last ~100 days (fast), then recomputes the tone-vs-own-history columns on
the full panel so they still use only earlier releases.
"""
import sys
from pathlib import Path

import pandas as pd

from earnings_agent.dataset import add_changes, add_returns, build_events, one_release_per_quarter

sys.path.insert(0, str(Path(__file__).parent))
from site_common import site_universe  # noqa: E402

PATH = "data/events.csv"
old = pd.read_csv(PATH)
start = (pd.Timestamp.today() - pd.Timedelta(days=100)).strftime("%Y-%m-%d")
end = pd.Timestamp.today().strftime("%Y-%m-%d")
# Companies still publishing (departed firms have no new releases): the website's universe,
# plus any S&P 500 or mid-cap member that has been quiet for a while.
u = pd.concat([site_universe(old)[["ticker", "cik"]],
               pd.read_csv("universe/sp500.csv").query("end != end")[["ticker", "cik"]],
               pd.read_csv("universe/midcaps.csv").query("end != end")[["ticker", "cik"]],
               pd.read_csv("universe/us_large.csv").query("end != end")[["ticker", "cik"]]]).drop_duplicates("ticker")
current = u.assign(cik=u["cik"].astype(int))
# Only firms that matter today: those due to report (last release over 70 days ago, or none)
# and those that reported in the last 30 days (their returns are still filling in).
last = pd.to_datetime(old["filed"], utc=True).groupby(old["ticker"]).max()
age = (pd.Timestamp.now(tz="UTC") - u["ticker"].map(last)).dt.days
# Plus those whose latest surprise is still missing: the accounts may have been filed since.
latest = old.assign(_t=pd.to_datetime(old["filed"], utc=True)).sort_values("_t").groupby("ticker").tail(1)
no_sue = set(latest[latest["sue"].isna()]["ticker"])
u = u[age.isna() | (age > 70) | (age <= 30) | ((age <= 95) & u["ticker"].isin(no_sue))]
print(len(u), "companies to rebuild")
new = build_events(u.to_dict("records"), start, end)
new["universe"] = new["ticker"].map(lambda t: old.loc[old.ticker == t, "universe"].iloc[0] if (old.ticker == t).any() else "midcap")
ev = pd.concat([old, new]).drop_duplicates(["ticker", "accession"], keep="last")
# Two share classes, one release (GOOG and GOOGL): each class keeps the whole history, with the
# reaction of its own share price.
copies = []
gone = set()
for cik, g in current.groupby("cik")["ticker"]:
    g = set(g)
    # A ticker that replaces another one (a class more traded, a new name) takes over its history.
    before = set(ev[ev["cik"] == cik]["ticker"]) - g if not ev["ticker"].isin(g).any() or len(g) > 1 else set()
    if before and not ev["ticker"].isin(g).any():
        gone |= before
        g |= before
    for t in sorted(g - gone) if len(g) > 1 else []:
        known = set(ev[ev["ticker"] == t]["accession"])
        other = ev[ev["ticker"].isin(set(g) - {t}) & ~ev["accession"].isin(known)].drop_duplicates("accession")
        if len(other):
            other = other.drop(columns=[c for c in other if c in ("day0", "benchmark") or c.startswith(("car_", "path_"))])
            other = other.assign(ticker=t, filed=pd.to_datetime(other["filed"], utc=True).dt.tz_convert("America/New_York"))
            copies.append(add_returns(other.reset_index(drop=True), "2015-01-01", end))
            print(t, len(other), "releases taken from its other share class")
if copies:
    ev = pd.concat([ev[~ev["ticker"].isin(gone)], *copies], ignore_index=True)
    ev["filed"] = ev["filed"].astype(str)
ev = one_release_per_quarter(ev.reset_index(drop=True))
ev["_t"] = pd.to_datetime(ev["filed"], utc=True)
ev = add_changes(ev.sort_values(["ticker", "_t"]).drop(columns="_t"))
ev["day0"] = pd.to_datetime(ev["day0"], format="mixed").dt.strftime("%Y-%m-%d")
ev.to_csv(PATH, index=False)
print(f"{len(old)} -> {len(ev)} events ({len(new)} rebuilt since {start})")
