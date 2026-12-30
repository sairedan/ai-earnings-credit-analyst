"""Debt checked against a second balance sheet, and forecasts read as numbers."""
import pandas as pd

from earnings_agent import credit, forecasts
from earnings_agent.xbrl import FactStore


def _store(rows, instants):
    facts = {}
    for concept, unit, start, end, val in rows:
        facts.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).append(
            dict(start=start, end=end, val=val, accn="x", fy=2026, fp="Q3", form="10-Q", filed="2026-11-01"))
    for concept, end, val in instants:
        facts.setdefault(concept, {"units": {}})["units"].setdefault("USD", []).append(
            dict(end=end, val=val, accn="x", fy=2026, fp="Q3", form="10-Q", filed="2026-11-01"))
    return FactStore(1, {"entityName": "T", "facts": {"us-gaap": facts}})


def test_partial_debt_is_replaced():
    fleet = {"total": 28.3e9, "leases": 3.3e9, "long": 24.6e9, "current": 0.4e9}
    assert credit.confirm_debt(6.0e9, None, fleet) == (25.0e9, "yahoo")
    assert credit.confirm_debt(24.5e9, None, fleet) == (24.5e9, None)      # agrees
    assert credit.confirm_debt(20e9, "parts", None) == (None, None)        # rebuilt, not confirmed
    assert credit.confirm_debt(1.3e9, None, {"total": 7e7, "leases": 7e7, "long": None, "current": None}) == (1.3e9, None)


def test_no_borrowing():
    s = _store([], [("Assets", "2026-09-30", 1e9)])
    p = credit._point(s, pd.Timestamp("2026-09-30"), None, {"2026-09-30": {"total": 5e7, "leases": 5e7, "long": None, "current": None}})
    assert p["debt_basis"] == "none" and p["debt"] is None


def test_rents_are_a_landlords_revenue():
    s = _store([("RevenueFromContractWithCustomerExcludingAssessedTax", "USD", "2026-07-01", "2026-09-30", 4e6),
                ("OperatingLeaseLeaseIncome", "USD", "2026-07-01", "2026-09-30", 381e6)], [])
    assert s.quarter("revenue", "2026-09-30").value == 381e6


def test_forecast_compared_with_last_release():
    head = "Acme reports third quarter 2026 results. "
    now = forecasts.read(head + "For the full year 2026, the Company expects total revenue of $4.5 billion to $4.6 billion and adjusted diluted EPS of $2.10 to $2.20.", 1.1e9)
    old = forecasts.read("Acme reports second quarter 2026 results. For the full year 2026, the Company expects total revenue of $4.4 billion to $4.5 billion and adjusted diluted EPS of $2.10 to $2.20.", 1.1e9)
    rows = {r["metric"]: r["status"] for r in forecasts.compare(now, old)}
    assert rows == {"revenue": "raised", "eps_adjusted": "kept"}


def test_what_is_not_a_forecast():
    head = "Acme reports third quarter 2026 results. Outlook. "
    # A result already reached, a segment, and the year compared with.
    assert not forecasts.read(head + "The company delivered record third quarter adjusted EPS of $5.92.", 1e9)
    assert not forecasts.read(head + "For the fourth quarter of 2026 we expect services revenue of $700 million.", 1e9)
    got = forecasts.read(head + "For fiscal 2027 we expect revenue of $4.1 billion to $4.2 billion, growth over fiscal 2026 of 8%.", 1e9)
    assert list(got) == [("revenue", "FY 2027")]


def test_next_quarter_plus_or_minus():
    got = forecasts.read("Third quarter 2026 results. Fourth Quarter 2026 Guidance Revenue of $735 million +/- $25 million", 7e8)
    assert got[("revenue", "Q4 2026")]["low"] == 710e6 and got[("revenue", "Q4 2026")]["high"] == 760e6


def test_four_quarters_needs_a_full_year_in_a_row():
    import pandas as pd

    from earnings_agent.market import four_quarters
    ends = pd.to_datetime(["2025-10-31", "2026-01-31", "2026-04-30", "2026-07-31"])
    q = pd.DataFrame([[10.0] * 4, [2.0] * 4], index=["Operating Income", "Reconciled Depreciation"], columns=ends)
    assert four_quarters(q)["ebitda"] == 48 and four_quarters(q)["interest"] is None
    assert four_quarters(q.drop(columns=ends[1])) == {}


def test_a_missing_target_is_carried_over_for_two_weeks():
    import sys
    from datetime import date, timedelta
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).parent.parent / "demo"))
    from yahoo_keep import keep
    new = {"analysts": {"n": 17, "target": {"mean": None}}}
    old = lambda days: {"fetched": str(date.today() - timedelta(days=days)), "analysts": {"n": 17, "target": {"mean": 68.0}}}  # noqa: E731
    assert keep(dict(new), old(2))["analysts"]["target"]["mean"] == 68.0
    assert keep(dict(new), old(20))["analysts"]["target"]["mean"] is None
