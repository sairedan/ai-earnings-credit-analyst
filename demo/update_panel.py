"""Adds new earnings releases to data/events.csv and refreshes the returns of recent ones.

Rebuilds only the last ~100 days (fast), then recomputes the tone-vs-own-history columns on
the full panel so they still use only earlier releases.
"""
import pandas as pd

from earnings_agent.cli import SP100_SAMPLE
from earnings_agent.dataset import add_changes, build_events

PATH = "data/events.csv"
old = pd.read_csv(PATH)
start = (pd.Timestamp.today() - pd.Timedelta(days=100)).strftime("%Y-%m-%d")
end = pd.Timestamp.today().strftime("%Y-%m-%d")
tickers = sorted(old.ticker.unique()) or SP100_SAMPLE
new = build_events([{"ticker": t} for t in tickers], start, end)
ev = pd.concat([old, new]).drop_duplicates("accession", keep="last")
ev["_t"] = pd.to_datetime(ev["filed"], utc=True)
ev = add_changes(ev.sort_values(["ticker", "_t"]).drop(columns="_t"))
ev["day0"] = pd.to_datetime(ev["day0"], format="mixed").dt.strftime("%Y-%m-%d")
ev.to_csv(PATH, index=False)
print(f"{len(old)} -> {len(ev)} events ({len(new)} rebuilt since {start})")
