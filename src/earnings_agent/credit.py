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
from .xbrl import ACQUIRED_RESEARCH, FactStore, impairment_ttm, sale_gains_ttm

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
    # How debt was obtained when no total is tagged: principal, parts, yahoo; none: no borrowing.
    debt_basis: str | None = None
    debt_checked: bool = False          # compared with Yahoo's balance sheet of the same quarter
    ebitda_source: str | None = None    # "yahoo" when XBRL lacks a line of the twelve months
    coverage_source: str | None = None
    no_interest: bool = False           # the interest bill is published nowhere (Apple)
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


def _debt_from_parts(store: FactStore, end, as_of, interest) -> tuple[float | None, str | None]:
    """Debt when no total is on the balance sheet: the principal given in the notes, else the kinds
    of borrowing added up. The interest bill has to fit (at most 15 % a year), and to add several
    kinds it must be known and at least 1 %, since a kind can hold another."""
    f = store.instant("debt_principal", end, as_of)
    parts = store.debt_by_type(end, as_of)
    leases = store.instant("debt_and_leases", end, as_of)
    for value, basis in ((leases.value if leases else None, None), (f.value if f else None, "principal"), (sum(parts.values()) or None, "parts")):
        if not value or (interest is not None and interest > 0.15 * value):
            continue
        # A principal smaller than the kinds tagged on the balance sheet covers one loan only.
        if basis != "parts" and parts and value < 0.8 * max(parts.values()):
            continue
        if basis == "parts" and len(parts) > 1 and (interest is None or interest < 0.01 * value):
            continue
        return float(value), basis
    return None, None


def second_source(outside: dict | None, end) -> dict | None:
    """Yahoo's balance sheet of the quarter ending on `end` (market.debt_history), if there is one."""
    for k, v in (outside or {}).items():
        if abs((pd.Timestamp(k) - pd.Timestamp(end)).days) <= 12:
            return v
    return None


def confirm_debt(debt, basis, other: dict | None) -> tuple[float | None, str | None]:
    """Compare the debt read from XBRL with a second source. XBRL debt is often tagged in pieces
    (Avis: 6 bn on the parent, 19 bn on the fleet), so a clear gap means a piece is missing or
    counted twice, and the second source is used. A debt rebuilt from pieces counts only if confirmed."""
    if other is None:
        return (None, None) if basis in ("principal", "parts") else (debt, basis)
    loans = [other[k] for k in ("long", "current") if other.get(k)]
    if not loans:
        return (None, None) if basis in ("principal", "parts") else (debt, basis)
    y = sum(loans)
    seen = [y, *([other["total"]] if other.get("total") else [])]
    if debt and (any(abs(debt - v) <= max(0.12 * v, 20e6) for v in seen) or min(seen) <= debt <= max(seen)):
        return debt, basis
    return y, "yahoo"


def _point(store: FactStore, end, as_of, outside: dict | None = None) -> dict:
    g = lambda n: (lambda f: f.value if f else None)(store.instant(n, end, as_of))  # noqa: E731
    cur = store.instant("debt_current", end, as_of)
    debt = total_debt(lambda n: (cur is not None and cur.concept == "DebtCurrent") if n == "current_is_all" else g(n))
    cash = _sum(g("cash"), g("short_term_investments"))
    intexp = store.ttm_flexible("interest_expense", end, as_of)
    if intexp is None:
        # Cash interest, from the cash flow statement.
        intexp = store.ttm_flexible("interest_paid", end, as_of)
    if intexp is None:
        intexp = store.ttm_flexible("interest_expense", end, as_of, annual=True)
    if intexp is None:
        intexp = store.ttm_flexible("interest_paid", end, as_of, annual=True)
    basis = None
    if debt is None:
        debt, basis = _debt_from_parts(store, end, as_of, intexp)
    other = second_source(outside, end)
    if as_of is None:  # the event study keeps to what was filed at the time
        debt, basis = confirm_debt(debt, basis, other)
    assets = g("total_assets")
    # No borrowing: nothing tagged over the last year, or a second balance sheet that shows none.
    shown_none = other is not None and not other.get("long") and not other.get("current")
    no_debt = bool(not debt and assets and (shown_none or (not store.borrows(end, as_of) and (intexp or 0) < 0.0015 * assets)))
    op = store.ttm_flexible("operating_income", end, as_of)
    gains, from_pretax = sale_gains_ttm(store, end, as_of), False
    if op is None:
        # No operating income line (many property trusts, utilities): pre-tax income before interest.
        pretax = store.ttm_flexible("pretax_income", end, as_of)
        if pretax is None:
            # Property trusts pay next to no tax and often tag no pre-tax line.
            income, tax = store.ttm_flexible("income_all_holders", end, as_of), store.ttm_flexible("income_tax", end, as_of, annual=True)
            if income is not None and store.ttm_flexible("lease_income", end, as_of, annual=True) is not None:
                pretax = income + (tax or 0.0)
        op = pretax + (intexp or 0.0) if pretax is not None and (intexp is not None or no_debt) else None
        op = op - gains if op is not None else None
        from_pretax, gains = True, 0.0
    da = store.ttm_flexible("d_and_a", end, as_of)
    if da is None:
        da = store.ttm_flexible("depreciation_only", end, as_of)
        if da is not None:
            da += store.ttm_flexible("intangible_amortization", end, as_of, annual=True) or 0.0
    if da is None:
        da = store.ttm_flexible("d_and_a", end, as_of, annual=True)
    # Write-downs are not cash: without this, one goodwill impairment reads as distress.
    if op is not None:
        written = impairment_ttm(store, end, as_of)
        sales = store.ttm("revenue", end, as_of)
        # A write-down of over half the year's sales next to a profit is a typing error in the
        # filing (Insight, $14 bn for $14 m).
        if op > 0 and sales and written > 0.5 * sales:
            written = 0.0
        op += written + impairment_ttm(store, end, as_of, ACQUIRED_RESEARCH)
    # An interest bill worth a fifth of the debt a year means part of the debt is missing, unless a
    # second balance sheet shows the same borrowings (repaid during the year, or royalties owed).
    confirmed = as_of is None and other is not None and (other.get("long") or other.get("current"))
    if debt and intexp and intexp > 0.2 * debt and not confirmed:
        debt = None
    ebitda = op + da if op is not None and da is not None else None
    out = {"debt": debt, "debt_basis": "none" if no_debt else basis, "debt_checked": other is not None, "work": (op, da, gains, intexp, from_pretax),
           "cash": cash, "ebitda_ttm": ebitda, "debt_due_12m": g("debt_current")}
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


def _set_ebitda(m: CreditMetrics, ebitda: float) -> None:
    m.ebitda_ttm = ebitda
    ok = m.debt is not None and ebitda > 0
    m.leverage = m.debt / ebitda if ok else None
    m.net_leverage = m.net_debt / ebitda if ok and m.net_debt is not None else None


def reconcile(m: CreditMetrics, work: tuple, income: dict | None) -> None:
    """Hold EBITDA against Yahoo's, which leaves one-off items out. The two definitions differ, so
    only three clear cases are acted on: a big sale inside operating income (Boeing), a property
    trust without an operating income line, and a ratio no company lives with."""
    op, da, gains, interest, from_pretax = work
    income = income or {}
    y = income.get("ebitda")
    if not y or y <= 0 or m.ebitda_ttm is None or not income.get("end") or abs((pd.Timestamp(income["end"]) - m.period_end).days) > 100:
        return
    if gains and m.ebitda_ttm > 1.4 * y and abs(m.ebitda_ttm - gains - y) < abs(m.ebitda_ttm - y):
        _set_ebitda(m, m.ebitda_ttm - gains)
        if interest and interest > 0:
            m.coverage = (op - gains) / interest
    if (from_pretax and not 0.75 <= m.ebitda_ttm / y <= 1.33) or (m.leverage is not None and m.leverage > 25 and m.debt / y < 25):
        _set_ebitda(m, y)
        m.ebitda_source = "yahoo"
        if da is not None and interest and interest > 0:  # Yahoo's own EBIT keeps the one-off items
            m.coverage, m.coverage_source = (y - da) / interest, "yahoo"


def fill_from(m: CreditMetrics, income: dict | None, interest: float | None = None) -> None:
    """Fill EBITDA and interest coverage with Yahoo's twelve months when XBRL cannot give them.
    `interest`: the XBRL interest bill, used when Yahoo has none."""
    income = dict(income or {})
    income["interest"] = income.get("interest") or interest
    near = income.get("end") and abs((pd.Timestamp(income["end"]) - m.period_end).days) <= 100
    if near and m.ebitda_ttm is None and income.get("ebitda") is not None:
        _set_ebitda(m, income["ebitda"])
        m.ebitda_source = "yahoo"
    if near and m.coverage is None and m.debt_basis != "none" and income.get("ebit") is not None and (income.get("interest") or 0) > 0:
        # Interest worth over 20 % of the debt, or under 0.2 %, is not the whole bill or not only it.
        if not m.debt or 0.002 <= income["interest"] / m.debt <= 0.2:
            m.coverage, m.coverage_source = income["ebit"] / income["interest"], "yahoo"
    m.no_interest = m.coverage is None and m.debt_basis != "none" and bool(near) and not income.get("interest")


def metrics(store: FactStore, period_end, as_of=None, outside: dict | None = None, income: dict | None = None) -> CreditMetrics:
    """`outside`: Yahoo's debt by quarter (market.debt_history), the check on the XBRL figure.
    `income`: Yahoo's last twelve months (market.income_ttm), for lines missing from XBRL."""
    now = _point(store, period_end, as_of, outside)
    base = pd.Timestamp(period_end) - pd.DateOffset(years=1)
    # A debt taken from Yahoo is compared only with a year-ago figure checked the same way.
    alone = now["debt_basis"] == "yahoo"
    year_ago = _point(store, base, as_of, outside)
    if alone and not year_ago["debt_checked"]:
        year_ago = {k: None for k in year_ago} | {"coverage": year_ago["coverage"]}
    work = now.pop("work")
    m = CreditMetrics(period_end=pd.Timestamp(period_end), **now)
    reconcile(m, work, income)
    fill_from(m, income, work[3])
    if m.leverage is not None and year_ago["leverage"] is not None and m.ebitda_source is None and m.ebitda_ttm == now["ebitda_ttm"]:
        m.leverage_yoy = m.leverage - year_ago["leverage"]
    if m.coverage is not None and year_ago["coverage"] is not None and m.coverage_source is None and m.coverage == now["coverage"]:
        m.coverage_yoy = m.coverage - year_ago["coverage"]
    # The same quarter a year before, or the one next to it when that quarter's total is not tagged.
    if m.debt is not None:
        for months in (0, -3, 3):
            end = base + pd.offsets.MonthEnd(0) + pd.offsets.MonthEnd(months) if months else base
            point = year_ago if not months else _point(store, end, as_of, outside)
            prior = point["debt"] if point["debt_checked"] or not alone else None
            if prior is not None:
                m.debt_prior, m.debt_prior_end = prior, end
                break
    m.alerts = alerts(m)
    return m


def from_yahoo(outside: dict | None, income: dict | None) -> CreditMetrics | None:
    """Ratios from Yahoo alone, for a company whose accounts are not in the SEC's XBRL database (JBS)."""
    if not outside or not income or income.get("ebitda") is None:
        return None
    end = max(outside)
    loans = sum(outside[end].get(k) or 0.0 for k in ("long", "current"))
    if not loans or abs((pd.Timestamp(income["end"]) - pd.Timestamp(end)).days) > 12:
        return None
    m = CreditMetrics(period_end=pd.Timestamp(end), debt=loans, cash=None, net_debt=None, ebitda_ttm=None, leverage=None,
                      net_leverage=None, coverage=None, debt_basis="yahoo", debt_checked=True)
    fill_from(m, income)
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
