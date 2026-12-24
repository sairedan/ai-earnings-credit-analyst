import pandas as pd

from earnings_agent.credit import is_financial, total_debt
from earnings_agent.xbrl import FactStore


def _facts(rows):
    return {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": rows}}}}}


def test_eps_filed_before_a_split_is_restated():
    raw = _facts([{"start": "2025-07-01", "end": "2025-09-30", "val": 5.87, "filed": "2025-10-22", "accn": "a", "form": "10-Q"},
                  {"start": "2026-07-01", "end": "2026-09-30", "val": 0.87, "filed": "2026-10-20", "accn": "b", "form": "10-Q"}])
    s = FactStore(1, raw, [(pd.Timestamp("2025-11-17"), 10.0)])
    a, b = s.quarter("eps_diluted", "2025-09-30").value, s.quarter("eps_diluted", "2026-09-30").value
    assert round(a, 3) == 0.587 and b == 0.87


def test_partial_debt_is_not_shown_as_total():
    assert total_debt({"commercial_paper": 71e9}.get) is None
    assert total_debt({"commercial_paper": 71e9, "debt_long_total": 460e9}.get) == 531e9
    split = {"debt_noncurrent": 124.9e9, "debt_current": 9.9e9}
    assert round(total_debt(split.get) / 1e9, 1) == 134.8


def test_banks_and_insurers_have_no_leverage_ratios():
    assert is_financial(6021) and is_financial(6311) and not is_financial(6798) and not is_financial(3571)
    # A bitcoin miner filed under "finance services": its debt is what matters most.
    assert not is_financial(6199, "IREN") and is_financial(6199, "AXP")
