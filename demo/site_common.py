"""Which companies the website shows: current S&P 500 members and US mid caps that published
earnings in the last 200 days. The event panel keeps everyone (departed firms included)."""
import pandas as pd


def site_universe(ev: pd.DataFrame) -> pd.DataFrame:
    sp = pd.read_csv("universe/sp500.csv")
    mid = pd.read_csv("universe/midcaps.csv")
    large = pd.read_csv("universe/us_large.csv")
    keep = set(sp[sp["end"].isna()]["ticker"]) | set(mid["ticker"]) | set(large["ticker"])
    last = ev.assign(_t=pd.to_datetime(ev["filed"], utc=True)).sort_values("_t").groupby("ticker").tail(1)
    last = last[last["_t"] > pd.Timestamp.now(tz="UTC") - pd.Timedelta(days=200)]
    out = last[last["ticker"].isin(keep)][["ticker", "cik", "accession"]].copy()
    big = set(large["ticker"])
    out["universe"] = out["ticker"].map(lambda t: "S&P 500" if t in set(sp["ticker"]) else "US large" if t in big else "Mid cap")
    return out.sort_values("ticker").reset_index(drop=True)
