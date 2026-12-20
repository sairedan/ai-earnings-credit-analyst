import numpy as np
import pandas as pd

from earnings_agent import evaluate, prices
from earnings_agent.dataset import standardized_surprise
from earnings_agent.scoring import LexiconScorer, guidance_rule
from earnings_agent.synthetic import make_events

SPEC = evaluate.ModelSpec("t", ["sue", "lex_tone", "s_lex_tone", "lex_guidance"])


def test_finds_planted_effect():
    ev = make_events(n_tickers=80, seed=1)
    s = evaluate.summarise(evaluate.walk_forward(ev, SPEC, "car_reaction"), n_perm=300)
    assert s["mean_ic"] > 0.05 and s["perm_p"] < 0.01


def test_null_world_finds_nothing():
    ev = make_events(n_tickers=80, tone_effect=0, drift_effect=0, sue_effect=0, credit_effect=0, seed=2)
    s = evaluate.summarise(evaluate.walk_forward(ev, SPEC, "car_reaction"), n_perm=300)
    assert abs(s["mean_ic"]) < 0.02 and s["perm_p"] > 0.01


def test_no_training_on_the_future():
    ev = make_events(n_tickers=30, seed=3)
    seen = []
    orig = evaluate._prep

    def spy(train, test, feats):
        q_start = pd.PeriodIndex(test["day0"], freq="Q")[0].start_time
        seen.append(pd.to_datetime(train["day0"]).max() < q_start - pd.Timedelta(days=30))
        return orig(train, test, feats)

    evaluate._prep = spy
    try:
        evaluate.walk_forward(ev, SPEC, "car_drift", min_train=50)
    finally:
        evaluate._prep = orig
    assert seen and all(seen)


def test_day0_follows_the_clock():
    cal = pd.bdate_range("2024-01-01", "2024-01-31")
    ny = "America/New_York"
    assert cal[prices.event_day0(pd.Timestamp("2024-01-10 07:00", tz=ny), cal)] == pd.Timestamp("2024-01-10")
    assert cal[prices.event_day0(pd.Timestamp("2024-01-10 16:05", tz=ny), cal)] == pd.Timestamp("2024-01-11")
    assert cal[prices.event_day0(pd.Timestamp("2024-01-12 16:30", tz=ny), cal)] == pd.Timestamp("2024-01-15")
    # UTC timestamps (as EDGAR gives them) are converted first: 21:05 UTC = 16:05 New York
    assert cal[prices.event_day0(pd.Timestamp("2024-01-10 21:05", tz="UTC"), cal)] == pd.Timestamp("2024-01-11")


def test_sue_uses_only_past_quarters():
    ends = pd.date_range("2015-03-31", periods=24, freq="QE")
    eps = pd.DataFrame({"end": ends, "eps": np.arange(24, dtype=float)})
    a = standardized_surprise(eps)
    eps.loc[23, "eps"] = 1000  # a shock in the last quarter must not change earlier SUEs
    b = standardized_surprise(eps)
    pd.testing.assert_series_equal(a.iloc[:23], b.iloc[:23])


def test_guidance_and_tone_rules():
    assert guidance_rule("The Company raised its full-year guidance for revenue.") == 1
    assert guidance_rule("We are lowering our fiscal 2025 outlook.") == -1
    assert guidance_rule("Outlook reaffirmed.") == 0
    lex = LexiconScorer()
    good = lex.score("Record revenue, strong growth and improved margins. We achieved excellent results.")
    bad = lex.score("Revenue declined, losses widened and we recorded an impairment due to weak demand.")
    assert good.tone > 0 > bad.tone


def test_pick_exhibit():
    from earnings_agent.sec import pick_exhibit

    items = [{"name": n} for n in ["xom-20261030.htm", "R1.htm", "livef8k3q26992.htm", "livef8k3q26991.htm",
                                   "0002115436-26-000018-index.html"]]
    assert pick_exhibit(items, "xom-20261030.htm") == "livef8k3q26991.htm"
    assert pick_exhibit([{"name": "a8k.htm"}, {"name": "ex-99_1.htm"}], "a8k.htm") == "ex-99_1.htm"
    assert pick_exhibit([{"name": "a8k.htm"}, {"name": "press.htm", "size": "900"}], "a8k.htm") == "press.htm"
