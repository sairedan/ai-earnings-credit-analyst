"""Market context from Yahoo Finance: analysts' views, next earnings date, options-implied move.

Free data, best effort: every field may be missing, and callers must cope with None.
"""
from __future__ import annotations

import math
import time
from datetime import date, datetime

import numpy as np
import pandas as pd
import yfinance as yf

from . import config

# Yahoo recommendation buckets mapped to a 0-10 scale (strong buy = 10).
REC_POINTS = {"strongBuy": 10.0, "buy": 7.5, "hold": 5.0, "sell": 2.5, "strongSell": 0.0}


def _num(v):
    try:
        v = float(v)
        return None if math.isnan(v) or math.isinf(v) else v
    except (TypeError, ValueError):
        return None


def analysts(t: yf.Ticker) -> dict:
    out: dict = {}
    try:
        rs = t.recommendations_summary
        if rs is not None and len(rs):
            r = rs.iloc[0]
            counts = {k: int(r.get(k, 0) or 0) for k in REC_POINTS}
            n = sum(counts.values())
            out["counts"] = counts
            out["n"] = n
            out["score10"] = round(sum(REC_POINTS[k] * c for k, c in counts.items()) / n, 1) if n else None
            hist = []
            for _, row in rs.iterrows():
                c = {k: int(row.get(k, 0) or 0) for k in REC_POINTS}
                m = sum(c.values())
                hist.append({"period": row["period"], "score10": round(sum(REC_POINTS[k] * v for k, v in c.items()) / m, 1) if m else None})
            out["history"] = hist
    except Exception:
        pass
    try:
        pt = t.analyst_price_targets or {}
        out["target"] = {k: _num(pt.get(k)) for k in ("current", "low", "mean", "median", "high")}
    except Exception:
        pass
    try:
        ud = t.upgrades_downgrades
        if ud is not None and len(ud):
            ud = ud.reset_index().head(8)
            out["actions"] = [{
                "date": f"{pd.Timestamp(r['GradeDate']):%Y-%m-%d}", "firm": r.get("Firm"), "to": r.get("ToGrade"),
                "from": r.get("FromGrade"), "action": r.get("Action"),
                "target": _num(r.get("currentPriceTarget")), "prior_target": _num(r.get("priorPriceTarget")),
            } for _, r in ud.iterrows()]
    except Exception:
        pass
    return out


def next_earnings(t: yf.Ticker) -> dict:
    try:
        c = t.calendar or {}
    except Exception:
        return {}
    d = c.get("Earnings Date") or []
    d = d[0] if isinstance(d, list) and d else None
    return {
        "date": d.isoformat() if isinstance(d, (date, datetime)) else None,
        "estimated": bool(c.get("Is Earnings Date Estimate", False)),
        "eps_avg": _num(c.get("Earnings Average")), "eps_low": _num(c.get("Earnings Low")),
        "eps_high": _num(c.get("Earnings High")), "rev_avg": _num(c.get("Revenue Average")),
        "rev_low": _num(c.get("Revenue Low")), "rev_high": _num(c.get("Revenue High")),
    }


def surprises(t: yf.Ticker) -> list[dict]:
    """Reported EPS against the analysts' consensus, last four quarters."""
    try:
        h = t.earnings_history
    except Exception:
        return []
    if h is None or not len(h):
        return []
    return [{"quarter": f"{pd.Timestamp(q):%Y-%m-%d}", "actual": _num(r.get("epsActual")),
             "estimate": _num(r.get("epsEstimate")), "surprise_pct": _num(r.get("surprisePercent"))}
            for q, r in h.iterrows()]


def implied_move(t: yf.Ticker, spot: float | None, earnings_day: str | None) -> dict | None:
    """Move priced by options for the first expiry after the earnings date.

    The at-the-money straddle costs about the expected absolute move, so straddle / spot is the
    market's own estimate of the earnings move. Mid-quotes when they exist, last trades otherwise.
    """
    if not spot or not earnings_day:
        return None
    try:
        exps = [e for e in t.options if e >= earnings_day]
    except Exception:
        return None
    if not exps:
        return None
    exp = exps[0]
    # Past ~10 days the straddle mostly prices ordinary volatility, not the earnings event.
    if (pd.Timestamp(exp) - pd.Timestamp(earnings_day)).days > 10:
        return None
    try:
        ch = t.option_chain(exp)
    except Exception:
        return None

    def price(df):
        df = df.assign(dist=(df["strike"] - spot).abs()).sort_values("dist").head(1)
        if df.empty:
            return None, None, None
        r = df.iloc[0]
        mid = (r["bid"] + r["ask"]) / 2 if r["bid"] > 0 and r["ask"] > 0 else None
        return float(r["strike"]), (mid or _num(r["lastPrice"])), _num(r["impliedVolatility"])

    k, c, ivc = price(ch.calls)
    _, p, ivp = price(ch.puts)
    if not c or not p:
        return None
    return {"expiry": exp, "strike": k, "straddle": round(c + p, 2), "move_pct": round((c + p) / spot * 100, 2),
            "iv": (round(float(np.nanmean([v for v in (ivc, ivp) if v and v > 0.02])) * 100, 1)
                   if any(v and v > 0.02 for v in (ivc, ivp)) else None)}


def prices(tickers: list[str], start: str, retries: int = 3, pause: float = 30) -> pd.DataFrame:
    """Adjusted closes, columns named as asked. Yahoo drops some symbols when it rate-limits,
    so whatever is missing is asked again, in smaller batches, after a pause."""
    want = sorted(set(tickers))
    got: dict[str, pd.Series] = {}
    for attempt in range(retries + 1):
        todo = [t for t in want if t not in got or got[t].count() < 20]
        if not todo:
            break
        if attempt:
            time.sleep(pause * attempt)
        size = 200 if attempt == 0 else 40
        for i in range(0, len(todo), size):
            batch = todo[i:i + size]
            syms = [config.yahoo_symbol(t) for t in batch]
            px = yf.download(syms, start=start, auto_adjust=True, progress=False, threads=attempt == 0)["Close"]
            if isinstance(px, pd.Series):
                px = px.to_frame(syms[0])
            for t, s in zip(batch, syms):
                if s in px and px[s].count() > (got[t].count() if t in got else 0):
                    got[t] = px[s]
    return pd.DataFrame(got).sort_index()


def multiples(info: dict) -> dict:
    """Valuation and profitability ratios as Yahoo publishes them; anything odd is left out."""
    def pick(key, lo, hi):
        v = _num(info.get(key))
        return v if v is not None and lo < v < hi else None
    return {"pe": pick("trailingPE", 0, 1000), "forward_pe": pick("forwardPE", 0, 1000),
            "ev_ebitda": pick("enterpriseToEbitda", 0, 500), "pb": pick("priceToBook", 0, 200),
            "dividend_yield": pick("trailingAnnualDividendYield", -1e-9, 0.15),
            "roe": pick("returnOnEquity", -5, 5), "roa": pick("returnOnAssets", -2, 2)}


def debt_history(y) -> dict:
    """Borrowings on Yahoo's quarterly balance sheets, leases apart: {quarter end: {total, leases,
    long, current}}. A quarter with no borrowing is kept, with empty values."""
    try:
        b = y.quarterly_balance_sheet
    except Exception:  # noqa: BLE001
        return {}
    if b is None or b.empty or "Total Assets" not in b.index:
        return {}
    names = {"total": "Total Debt", "leases": "Capital Lease Obligations", "long": "Long Term Debt", "current": "Current Debt"}
    return {f"{pd.Timestamp(c):%Y-%m-%d}": {k: float(b.at[n, c]) if n in b.index and pd.notna(b.at[n, c]) else None for k, n in names.items()}
            for c in b.columns if pd.notna(b.at["Total Assets", c])}


def income_ttm(y) -> dict:
    """Yahoo's EBITDA, EBIT and interest expense over the last twelve months, with the quarter they
    end on: they stand in for lines a company does not tag in XBRL."""
    try:
        q = y.ttm_income_stmt
    except Exception:  # noqa: BLE001
        q = None
    if q is not None and not q.empty:
        c = max(q.columns)
        get = lambda n: float(q.at[n, c]) if n in q.index and pd.notna(q.at[n, c]) else None  # noqa: E731
        out = {"end": f"{pd.Timestamp(c):%Y-%m-%d}", "ebitda": get("Normalized EBITDA") or get("EBITDA"), "ebit": get("EBIT"),
               "interest": get("Interest Expense") or get("Interest Expense Non Operating")}
        if out["ebitda"] is not None or out["ebit"] is not None:
            return out
    try:
        return four_quarters(y.quarterly_income_stmt)
    except Exception:  # noqa: BLE001
        return {}


def four_quarters(q) -> dict:
    """The same from the last four quarters in a row, when Yahoo has not made its twelve-month
    column yet: operating income plus depreciation, free of gains on businesses sold."""
    if q is None or q.empty or "Operating Income" not in q.index or "Reconciled Depreciation" not in q.index:
        return {}
    q = q.loc[:, q.loc["Operating Income"].notna() & q.loc["Reconciled Depreciation"].notna()]
    ends = sorted(pd.Timestamp(c) for c in q.columns)[-4:]
    if len(ends) < 4 or any(not 80 <= (b - a).days <= 100 for a, b in zip(ends, ends[1:])):
        return {}
    total = lambda n: float(q.loc[n, ends].sum()) if n in q.index and q.loc[n, ends].notna().all() else None  # noqa: E731
    op = total("Operating Income")
    return {"end": f"{ends[-1]:%Y-%m-%d}", "ebitda": op + total("Reconciled Depreciation"), "ebit": op, "interest": total("Interest Expense")}


def profile(y) -> dict:
    """Industry, size, valuation ratios and Yahoo's own quarterly revenue and debt (independent
    checks of the figures read from XBRL). Missing values stay missing."""
    try:
        info = y.info or {}
    except Exception:  # noqa: BLE001
        info = {}
    revenue = {}
    try:
        q = y.quarterly_income_stmt
        if q is not None and "Total Revenue" in q.index:
            revenue = {f"{pd.Timestamp(c):%Y-%m-%d}": float(v) for c, v in q.loc["Total Revenue"].items() if pd.notna(v)}
    except Exception:  # noqa: BLE001
        pass
    return {"industry": info.get("industry"), "market_cap": _num(info.get("marketCap")),
            "multiples": multiples(info), "y_revenue": revenue, "y_debt": debt_history(y), "y_ttm": income_ttm(y), "profile_ok": bool(info.get("quoteType"))}
