import pandas as pd

from earnings_agent.credit import atypical
from earnings_agent.dataset import one_release_per_quarter
from earnings_agent.scoring import guidance_status


def _row(filed, n, q="2026-09-30", t="TSLA"):
    return {"ticker": t, "quarter_end": q, "filed": filed, "n_chars": n, "accession": f"{t}{filed}"}


def test_the_deliveries_update_does_not_carry_the_surprise():
    ev = pd.DataFrame([_row("2026-07-22 16:30:00-04:00", 41000, "2026-06-30"),
                       _row("2026-10-02 09:00:00-04:00", 4000), _row("2026-10-21 16:41:00-04:00", 38000)])
    assert list(one_release_per_quarter(ev)["n_chars"]) == [41000, 38000]


def test_a_long_presentation_does_not_replace_the_results():
    ev = pd.DataFrame([_row("2026-08-04 07:00:00-04:00", 29000, "2026-06-30"),
                       _row("2026-11-03 07:00:00-05:00", 30000), _row("2026-11-16 07:00:00-05:00", 56000)])
    assert list(one_release_per_quarter(ev)["n_chars"]) == [29000, 30000]


def test_guidance_that_cannot_be_read_is_not_called_unchanged():
    assert guidance_status("2026 Guidance Low High Net earnings $ 4.05 $ 4.15 Core FFO $ 6.25 $ 6.29") == "unread"
    assert guidance_status("The company is narrowing its 2026 adjusted EPS guidance range to $6.70 to $6.80.") == "kept"
    assert guidance_status("We are raising our full-year guidance to $5.") == "change"
    assert guidance_status("Credit ratings: A2 (Outlook Stable). Revenue was $5 million.") == "none"


def test_one_off_ratios_are_withheld():
    assert atypical(130, 128) and atypical(14.4, 11.3) and not atypical(3.8, None) and not atypical(None, None)
