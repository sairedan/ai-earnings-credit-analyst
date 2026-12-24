"""Daily prices and abnormal returns around an event."""
from __future__ import annotations

import pandas as pd

from . import config


def load_prices(tickers: list[str], start: str, end: str) -> pd.DataFrame:
    """Adjusted daily closes, cached as one CSV per ticker."""
    import yfinance as yf

    out = {}
    for t in sorted(set(tickers) | {config.MARKET_TICKER}):
        path = config.CACHE_DIR / "prices" / f"{t}.csv"
        df = pd.read_csv(path, index_col=0, parse_dates=True) if path.exists() else None
        # Reuse the cache only if it covers the requested dates (with a few days of slack).
        if df is None or df.index.min() > pd.Timestamp(start) + pd.Timedelta(days=7) \
                or df.index.max() < min(pd.Timestamp(end), pd.Timestamp.today().normalize()) - pd.Timedelta(days=7):
            df = yf.download(config.yahoo_symbol(t), start=start, end=end, auto_adjust=True, progress=False, multi_level_index=False)
            if df.empty:
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(path)
        out[t] = df["Close"]
    return pd.DataFrame(out).sort_index()


def event_day0(filed: pd.Timestamp, calendar: pd.DatetimeIndex) -> int | None:
    """Index of the first session whose close can reflect the release.

    Filed before 9:30 New York time: that day's session. Filed during or after the session
    (most releases come out after 16:00): the next session. Using the acceptance timestamp,
    not the filing date, is what keeps day 0 honest.
    """
    if filed.tzinfo is not None:
        filed = filed.tz_convert("America/New_York").tz_localize(None)
    day = filed.normalize()
    before_open = (filed.hour, filed.minute) < (9, 30)
    pos = calendar.searchsorted(day, side="left" if before_open else "right")
    return int(pos) if pos < len(calendar) else None


def abnormal_returns(closes: pd.DataFrame, ticker: str, benchmark: str | None = None) -> pd.Series:
    """Benchmark-adjusted log return: stock minus market (SPY) or minus its sector ETF.
    Simple and transparent; a market-model beta adds little over 1-20 day windows."""
    import numpy as np

    r = np.log(closes).diff()
    ref = r[benchmark or config.MARKET_TICKER]
    # Sector ETFs launched late (XLRE 2015, XLC 2018): fall back to the market before that.
    ref = ref.fillna(r[config.MARKET_TICKER])
    return (r[ticker] - ref).rename(ticker)


# SIC code ranges -> SPDR sector ETF. First match wins, so specific ranges come first.
SECTOR_ETF = [
    ((6798, 6798), "XLRE"), ((6500, 6553), "XLRE"),
    ((6000, 6799), "XLF"),
    ((2830, 2836), "XLV"), ((3841, 3851), "XLV"), ((8000, 8099), "XLV"), ((8731, 8731), "XLV"),
    ((3570, 3579), "XLK"), ((3600, 3699), "XLK"), ((3661, 3679), "XLK"), ((7370, 7379), "XLK"), ((3820, 3829), "XLK"),
    ((4800, 4899), "XLC"), ((7810, 7899), "XLC"), ((2710, 2741), "XLC"),
    ((1300, 1399), "XLE"), ((2900, 2999), "XLE"), ((4610, 4619), "XLE"),
    ((4900, 4999), "XLU"),
    ((2000, 2199), "XLP"), ((2840, 2844), "XLP"), ((5400, 5499), "XLP"), ((5140, 5149), "XLP"),
    ((3711, 3716), "XLY"), ((5200, 5999), "XLY"), ((7000, 7099), "XLY"), ((5800, 5899), "XLY"), ((2300, 2399), "XLY"),
    ((1000, 1099), "XLB"), ((1400, 1499), "XLB"), ((2600, 2699), "XLB"), ((2800, 2829), "XLB"), ((3300, 3399), "XLB"),
    ((3400, 3569), "XLI"), ((3580, 3599), "XLI"), ((3720, 3729), "XLI"), ((4000, 4799), "XLI"), ((1500, 1799), "XLI"),
]


_path = config.ROOT / "universe" / "not_financial.csv"
_own = pd.read_csv(_path).dropna(subset=["benchmark"]) if _path.exists() else pd.DataFrame(columns=["ticker", "benchmark"])
OWN_BENCHMARK = dict(zip(_own["ticker"], _own["benchmark"]))   # SIC code says finance, business says otherwise


def benchmark_for(sic: int | float | None, ticker: str | None = None) -> str:
    """Sector ETF if config.BENCHMARK == 'sector' and the SIC code maps to one, else SPY."""
    if config.BENCHMARK == "sector" and ticker in OWN_BENCHMARK:
        return OWN_BENCHMARK[ticker]
    if config.BENCHMARK != "sector" or sic is None or pd.isna(sic):
        return config.MARKET_TICKER
    for (lo, hi), etf in SECTOR_ETF:
        if lo <= int(sic) <= hi:
            return etf
    return config.MARKET_TICKER


def window_car(ar: pd.Series, day0: int, window: tuple[int, int]) -> float:
    lo, hi = day0 + window[0], day0 + window[1]
    if lo < 1 or hi >= len(ar):
        return float("nan")
    chunk = ar.iloc[lo : hi + 1]
    return float(chunk.sum()) if chunk.notna().all() else float("nan")
