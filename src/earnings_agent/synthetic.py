"""Synthetic event panel with a known, planted effect.

Used by the tests and by `demo --synthetic` so the whole pipeline runs offline in
seconds. If the evaluation cannot find an effect that we planted, or finds one we did
not plant, the evaluation is broken; that is the point of this file.

The world: each release has a true "news" variable (tone change, guidance). The market
reacts to it. The dictionary sees the news with a lot of noise, the LLM with less, so a
working pipeline should rank LLM > dictionary > nothing. Credit has a small effect.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def make_events(n_tickers: int = 150, start: str = "2010-01-01", end: str = "2025-12-31",
                tone_effect: float = 0.004, drift_effect: float = 0.0015, sue_effect: float = 0.02,
                credit_effect: float = 0.002, seed: int = 7) -> pd.DataFrame:
    """Effects are abnormal log returns per 1 s.d. of the true signal.
    Set them all to 0 for a null world in which nothing should be found."""
    rng = np.random.default_rng(seed)
    quarters = pd.period_range(start, end, freq="Q")
    rows = []
    for i in range(n_tickers):
        firm_tone = rng.normal(0.1, 0.2)  # some firms always sound upbeat
        lev = abs(rng.normal(2.0, 1.0))
        prev_lex = prev_llm = firm_tone
        for q in quarters:
            day0 = q.start_time + pd.Timedelta(days=int(rng.integers(20, 50))) + pd.offsets.BDay(0)
            sue = rng.standard_t(5)
            news = rng.normal()                       # true tone change, in s.d.
            guidance = int(rng.choice([-1, 0, 1], p=[0.12, 0.73, 0.15]))
            lev_yoy = rng.normal(0, 0.4)
            lev = max(0.0, lev + lev_yoy / 4)
            # What each scorer observes
            lex_tone = np.clip(firm_tone + 0.05 * sue + 0.10 * news + rng.normal(0, 0.12), -1, 1)
            llm_tone = np.clip(firm_tone + 0.05 * sue + 0.15 * news + rng.normal(0, 0.05), -1, 1)
            lex_g = guidance if rng.random() < 0.6 else 0
            llm_g = guidance if rng.random() < 0.9 else 0
            react = (sue_effect * np.tanh(sue / 2) + tone_effect * news + 2 * tone_effect * guidance
                     - credit_effect * lev_yoy / 0.4 + rng.normal(0, 0.06))
            drift = 0.2 * sue_effect * np.tanh(sue / 2) + drift_effect * news + rng.normal(0, 0.08)
            row = {
                "ticker": f"F{i:03d}", "filed": day0 - pd.Timedelta(hours=8), "day0": day0, "sic": 3570,
                "sue": sue, "lex_tone": lex_tone, "d_lex_tone": lex_tone - prev_lex, "lex_guidance": lex_g,
                "lex_uncertainty": abs(rng.normal(0.02, 0.005)),
                "llm_tone": llm_tone, "d_llm_tone": llm_tone - prev_llm, "llm_guidance": float(llm_g),
                "llm_uncertainty": float(np.clip(rng.normal(0.3, 0.1), 0, 1)),
                "llm_text_surprise": float(np.clip(0.3 * np.tanh(sue) + rng.normal(0, 0.3), -1, 1)),
                "llm_credit_net": int(rng.integers(-1, 2)), "llm_red_flags": int(rng.poisson(0.3)),
                "cr_leverage": lev, "cr_leverage_yoy": lev_yoy, "cr_coverage": 12 / (1 + lev),
                "cr_n_credit_alerts": int(lev > 3.5) + int(lev_yoy > 0.5),
                "car_reaction": react, "car_drift": drift,
            }
            # Daily path: noise before, reaction on days 0-1, drift spread over days 2-20.
            for k in range(-5, 21):
                if k < 0:
                    ar = rng.normal(0, 0.004)
                elif k <= 1:
                    ar = react / 2
                else:
                    ar = drift / 19
                row[f"ar_{k}"] = ar
            rows.append(row)
            prev_lex, prev_llm = lex_tone, llm_tone
    from .dataset import add_changes

    return add_changes(pd.DataFrame(rows).drop(columns=["d_lex_tone", "d_llm_tone"]))
