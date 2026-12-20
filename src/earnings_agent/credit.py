"""Credit metrics computed from XBRL only, so every number is reported, not generated.

Definitions (stated in the note so a reader can check them):
  total debt   = current debt + non-current debt + commercial paper / short-term borrowings
  EBITDA (TTM) = operating income + depreciation & amortisation, last four quarters
  leverage     = total debt / EBITDA;  net leverage = (debt - cash - short-term investments) / EBITDA
  coverage     = operating income (TTM) / interest expense (TTM)
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from .xbrl import FactStore

THRESHOLDS = {"leverage": 3.5, "coverage": 3.0, "leverage_jump": 0.5}


@dataclass
class CreditMetrics:
    period_end: pd.Timestamp
    debt: float | None = None
    cash: float | None = None
    net_debt: float | None = None
    ebitda_ttm: float | None = None
    leverage: float | None = None
    net_leverage: float | None = None
    coverage: float | None = None
    leverage_yoy: float | None = None   # change in leverage vs four quarters earlier
    coverage_yoy: float | None = None
    debt_due_12m: float | None = None
    alerts: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d.pop("alerts")
        return d


def _sum(*vals):
    vals = [v for v in vals if v is not None]
    return float(sum(vals)) if vals else None


def _point(store: FactStore, end, as_of) -> dict:
    g = lambda n: (lambda f: f.value if f else None)(store.instant(n, end, as_of))  # noqa: E731
    debt = _sum(g("debt_current"), g("debt_noncurrent"), g("commercial_paper"))
    cash = _sum(g("cash"), g("short_term_investments"))
    op = store.ttm("operating_income", end, as_of)
    da = store.ttm("d_and_a", end, as_of)
    intexp = store.ttm("interest_expense", end, as_of)
    ebitda = op + da if op is not None and da is not None else None
    out = {"debt": debt, "cash": cash, "ebitda_ttm": ebitda, "debt_due_12m": g("debt_current")}
    out["net_debt"] = debt - cash if debt is not None and cash is not None else None
    out["leverage"] = debt / ebitda if debt is not None and ebitda and ebitda > 0 else None
    out["net_leverage"] = out["net_debt"] / ebitda if out["net_debt"] is not None and ebitda and ebitda > 0 else None
    out["coverage"] = op / intexp if op is not None and intexp and intexp > 0 else None
    return out


def metrics(store: FactStore, period_end, as_of=None) -> CreditMetrics:
    now = _point(store, period_end, as_of)
    year_ago = _point(store, pd.Timestamp(period_end) - pd.DateOffset(years=1), as_of)
    m = CreditMetrics(period_end=pd.Timestamp(period_end), **now)
    if m.leverage is not None and year_ago["leverage"] is not None:
        m.leverage_yoy = m.leverage - year_ago["leverage"]
    if m.coverage is not None and year_ago["coverage"] is not None:
        m.coverage_yoy = m.coverage - year_ago["coverage"]
    m.alerts = alerts(m)
    return m


def alerts(m: CreditMetrics) -> list[str]:
    a = []
    if m.leverage is not None and m.leverage > THRESHOLDS["leverage"]:
        a.append(f"Leverage {m.leverage:.1f}x is above {THRESHOLDS['leverage']}x")
    if m.leverage_yoy is not None and m.leverage_yoy > THRESHOLDS["leverage_jump"]:
        a.append(f"Leverage up {m.leverage_yoy:+.1f}x in a year")
    if m.coverage is not None and m.coverage < THRESHOLDS["coverage"]:
        a.append(f"Interest coverage {m.coverage:.1f}x is below {THRESHOLDS['coverage']}x")
    if m.ebitda_ttm is not None and m.ebitda_ttm <= 0:
        a.append("EBITDA over the last 12 months is negative")
    if m.debt_due_12m and m.cash is not None and m.debt_due_12m > m.cash:
        a.append("Debt due within 12 months exceeds cash and short-term investments")
    return a


def credit_features(store: FactStore, release_time) -> dict:
    """Event-study features, using only facts filed before the release day.

    The current quarter's 10-Q usually comes after the release, so these are in effect
    last quarter's ratios. That is the honest choice: no peeking at unfiled numbers."""
    ends = store.quarter_ends(as_of=release_time)
    if not ends:
        return {}
    m = metrics(store, ends[-1], as_of=release_time)
    f = {k: getattr(m, k) for k in ("leverage", "net_leverage", "coverage", "leverage_yoy", "coverage_yoy")}
    f["n_credit_alerts"] = len(m.alerts)
    return {f"cr_{k}": (np.nan if v is None else v) for k, v in f.items()}
