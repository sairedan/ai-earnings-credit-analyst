"""The bot's 0-10 score for an earnings release.

The score is the release's predicted 2-day abnormal reaction (days 0 to +1) from the
"SUE + text" model, ranked against every past prediction: 10 = the best releases in the
panel's history, 5 = typical, 0 = the worst. It grades the *release*, the thing the
event study shows the market prices within two sessions; it is not a forecast of returns
after day +1 (none of the signals predicts those out of sample).

Sub-scores rank each ingredient the same way, so a reader sees why a release scored as it did.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .evaluate import LEX, ModelSpec, _prep, walk_forward

FEATURES = ["sue", *LEX]
SPEC = ModelSpec("Bot score (SUE + text)", FEATURES)
TARGET = "car_reaction"

# Sub-scores: feature, label, direction (+1: higher is better).
SUBSCORES = [
    ("sue", "Earnings surprise (SUE)", 1),
    ("lex_guidance", "Guidance", 1),
    ("lex_tone", "Tone of the release", 1),
    ("s_lex_tone", "Tone vs the firm's own history", 1),
    ("s_lex_uncertainty", "Uncertainty vs own history", -1),
    ("cr_leverage", "Balance sheet (debt / EBITDA)", -1),
]


def _rank10(ref: np.ndarray, x) -> float | None:
    ref = ref[~np.isnan(ref)]
    if x is None or (isinstance(x, float) and np.isnan(x)) or not len(ref):
        return None
    # Mid-rank so ties (e.g. guidance = 0) land in the middle of their group.
    return round(10 * (np.sum(ref < x) + 0.5 * np.sum(ref == x)) / len(ref), 1)


@dataclass
class BotScorer:
    beta: np.ndarray
    train: pd.DataFrame
    ref_pred: np.ndarray

    @classmethod
    def fit(cls, ev: pd.DataFrame) -> "BotScorer":
        train = ev.dropna(subset=[TARGET]).copy()
        xtr, _ = _prep(train, train.head(1), FEATURES)
        beta, *_ = np.linalg.lstsq(xtr, train[TARGET].to_numpy(), rcond=None)
        return cls(beta=beta, train=train, ref_pred=xtr @ beta)

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        _, x = _prep(self.train, rows, FEATURES)
        return x @ self.beta

    def score(self, row: pd.Series) -> dict:
        pred = float(self.predict(row.to_frame().T)[0])
        subs = []
        for f, label, sign in SUBSCORES:
            if f not in self.train.columns:
                continue
            v = row.get(f)
            v = None if v is None or pd.isna(v) else float(v)
            s = _rank10(sign * self.train[f].astype(float).to_numpy(), None if v is None else sign * v)
            subs.append({"feature": f, "label": label, "value": v, "score10": s})
        return {"score10": _rank10(self.ref_pred, pred), "pred_bps": round(1e4 * pred, 1), "subscores": subs}


def validate(ev: pd.DataFrame, buckets: int = 5) -> pd.DataFrame:
    """Out-of-sample check: walk-forward predictions turned into 0-10 scores within each
    quarter, then the average 2-day abnormal reaction per score bucket."""
    oos = walk_forward(ev, SPEC, TARGET)
    oos["score10"] = oos.groupby("q")["pred"].rank(pct=True) * 10
    oos["bucket"] = pd.cut(oos["score10"], np.linspace(0, 10, buckets + 1), include_lowest=True)
    g = oos.groupby("bucket", observed=True)["y"]
    return pd.DataFrame({
        "bucket": [f"{max(b.left, 0):.0f}–{b.right:.0f}" for b in g.mean().index],
        "mean_reaction_pct": (100 * g.mean()).round(2).to_numpy(),
        "share_positive_pct": (100 * g.apply(lambda s: (s > 0).mean())).round(1).to_numpy(),
        "n": g.size().to_numpy(),
    })
