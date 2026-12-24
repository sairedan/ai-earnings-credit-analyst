"""Credit metrics computed from XBRL only, so every number is reported, not generated.

Definitions (stated in the note so a reader can check them):
  total debt   = current debt + non-current debt + commercial paper / short-term borrowings
  EBITDA (TTM) = operating income + depreciation & amortisation, last four quarters, with
                 write-downs and expensed acquired research added back. Without an operating
                 income line: pre-tax income + interest
  leverage     = total debt / EBITDA;  net leverage = (debt - cash - short-term investments) / EBITDA
  coverage     = operating income (TTM) / interest expense (TTM), or interest paid if not tagged
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from . import config
from .xbrl import ACQUIRED_RESEARCH, FactStore, impairment_ttm

# The SEC code alone puts bitcoin miners, exchanges or insurance brokers among the banks.
_path = config.ROOT / "universe" / "not_financial.csv"
NOT_FINANCIAL = frozenset(pd.read_csv(_path)["ticker"]) if _path.exists() else frozenset()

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
    debt_prior: float | None = None     # total debt about a year earlier, at debt_prior_end
    debt_prior_end: pd.Timestamp | None = None
    principal: float | None = None      # debt principal from the notes, when no total is tagged
    alerts: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        d = asdict(self)
        d.pop("alerts")
        return d


def _sum(*vals):
    vals = [v for v in vals if v is not None]
    return float(sum(vals)) if vals else None


def total_debt(get) -> float | None:
    """All borrowings, or None when only a part is tagged: a partial figure shown as the total is
    worse than no figure. `get(name)` returns the reported value or None."""
    combined = get("debt_all")
    if combined is not None:
        return combined
    current, noncurrent, short = get("debt_current"), get("debt_noncurrent"), get("commercial_paper")
    long_total = get("debt_long_total")
    built = None
    if noncurrent is not None:
        # DebtCurrent already holds short-term borrowings; the other current tags do not. When no
        # current figure is tagged, short-term borrowings stand in for it.
        built = noncurrent + (current or 0) + (0 if current is not None and get("current_is_all") else short or 0)
    if long_total is not None:
        whole = long_total + (short or 0)
        if built is None or whole > 1.1 * built:
            return float(whole)
    if built is not None:
        return float(built)
    notes = get("notes_payable")
    return None if notes is None else float(notes + (short or 0))


def _point(store: FactStore, end, as_of) -> dict:
    g = lambda n: (lambda f: f.value if f else None)(store.instant(n, end, as_of))  # noqa: E731
    cur = store.instant("debt_current", end, as_of)
    debt = total_debt(lambda n: (cur is not None and cur.concept == "DebtCurrent") if n == "current_is_all" else g(n))
    cash = _sum(g("cash"), g("short_term_investments"))
    intexp = store.ttm("interest_expense", end, as_of)
    if intexp is None:
        intexp = store.ttm("interest_paid", end, as_of)   # cash interest, from the cash flow statement
    op = store.ttm("operating_income", end, as_of)
    if op is None:
        # No operating income line (many property trusts, utilities): pre-tax income before interest.
        pretax = store.ttm("pretax_income", end, as_of)
        op = pretax + intexp if pretax is not None and intexp is not None else None
    da = store.ttm("d_and_a", end, as_of)
    if da is None:
        da = store.ttm("depreciation_only", end, as_of)
        if da is not None:
            da += store.ttm("intangible_amortization", end, as_of) or 0.0
    # Write-downs are not cash: without this, one goodwill impairment reads as distress.
    if op is not None:
        op += impairment_ttm(store, end, as_of) + impairment_ttm(store, end, as_of, ACQUIRED_RESEARCH)
    # An interest bill worth a quarter of the debt a year means part of the debt is missing.
    if debt and intexp and intexp > 0.2 * debt:
        debt = None
    ebitda = op + da if op is not None and da is not None else None
    out = {"debt": debt, "cash": cash, "ebitda_ttm": ebitda, "debt_due_12m": g("debt_current")}
    out["net_debt"] = debt - cash if debt is not None and cash is not None else None
    out["leverage"] = debt / ebitda if debt is not None and ebitda and ebitda > 0 else None
    out["net_leverage"] = out["net_debt"] / ebitda if out["net_debt"] is not None and ebitda and ebitda > 0 else None
    out["coverage"] = op / intexp if op is not None and intexp and intexp > 0 else None
    return out


def is_financial(sic, ticker: str | None = None) -> bool:
    """Banks, brokers and insurers: borrowing is their raw material, so debt / EBITDA and interest
    coverage say nothing about them. Property trusts (SIC 6798) keep their ratios, and so do the
    companies of universe/not_financial.csv, whatever their SIC code says."""
    if ticker in NOT_FINANCIAL:
        return False
    return sic is not None and not pd.isna(sic) and 6000 <= int(sic) <= 6411


def metrics(store: FactStore, period_end, as_of=None) -> CreditMetrics:
    now = _point(store, period_end, as_of)
    year_ago = _point(store, pd.Timestamp(period_end) - pd.DateOffset(years=1), as_of)
    m = CreditMetrics(period_end=pd.Timestamp(period_end), **now)
    if m.leverage is not None and year_ago["leverage"] is not None:
        m.leverage_yoy = m.leverage - year_ago["leverage"]
    if m.coverage is not None and year_ago["coverage"] is not None:
        m.coverage_yoy = m.coverage - year_ago["coverage"]
    # The same quarter a year before, or the one next to it when that quarter's total is not tagged.
    base = pd.Timestamp(period_end) - pd.DateOffset(years=1)
    if m.debt is not None:
        for months in (0, -3, 3):
            end = base + pd.offsets.MonthEnd(0) + pd.offsets.MonthEnd(months) if months else base
            prior = year_ago["debt"] if not months else _point(store, end, as_of)["debt"]
            if prior is not None:
                m.debt_prior, m.debt_prior_end = prior, end
                break
    if m.debt is None:
        f = store.instant("debt_principal", period_end, as_of)
        m.principal = f.value if f else None
    m.alerts = alerts(m)
    return m


def atypical(leverage, leverage_yoy) -> bool:
    """A ratio this far from normal says EBITDA was hit by something one-off, or misread: it is
    withheld from the site until someone has looked at it."""
    return leverage is not None and (leverage > 25 or (leverage_yoy is not None and leverage_yoy > 10))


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
