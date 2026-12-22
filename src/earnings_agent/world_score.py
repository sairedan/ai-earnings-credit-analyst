"""The bot's 0-10 score where no 8-K exists (foreign markets, foreign issuers listed in the US).

Without a press release in a common format, the score uses what Yahoo Finance gives for every
market: reported EPS against the analysts' consensus. Same recipe as the main score: an OLS
fit of the 2-day reaction (net of the local index) on the surprise, then a rank against every
past prediction. Validated the same way, out of sample with a yearly refit.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .evaluate import ModelSpec, _prep, walk_forward
from .score import _rank10

FEATURES = ["surprise_px", "surprise_sue", "beat"]
TARGET = "car"
LABELS = {"surprise_px": "Surprise vs consensus (en % du cours)", "surprise_sue": "Surprise vs ses surprises passées",
          "beat": "Bat / manque le consensus"}


def _ready(ev: pd.DataFrame) -> pd.DataFrame:
    ev = ev.copy()
    ev["day0"] = pd.to_datetime(ev["day"])
    return ev


@dataclass
class WorldScorer:
    beta: np.ndarray
    train: pd.DataFrame
    ref_pred: np.ndarray

    @classmethod
    def fit(cls, ev: pd.DataFrame) -> "WorldScorer":
        train = _ready(ev).dropna(subset=[TARGET])
        xtr, _ = _prep(train, train.head(1), FEATURES)
        beta, *_ = np.linalg.lstsq(xtr, train[TARGET].to_numpy(), rcond=None)
        return cls(beta, train, xtr @ beta)

    def score(self, row: pd.Series) -> dict:
        x = self.train[FEATURES].astype(float)
        lo, hi = x.quantile(0.01), x.quantile(0.99)
        xc = x.clip(lo, hi, axis=1)
        mu, sd = xc.mean(), xc.std().replace(0, 1)
        total, steps = float(self.beta[0]), []
        for i, f in enumerate(FEATURES, start=1):
            v = row.get(f)
            v = None if v is None or pd.isna(v) else float(v)
            z = 0.0 if v is None else (min(max(v, lo[f]), hi[f]) - mu[f]) / sd[f]
            total += self.beta[i] * z
            steps.append({"feature": f, "label": LABELS[f], "raw": v, "z": z, "weight_bps": 1e4 * self.beta[i],
                          "contrib_bps": 1e4 * self.beta[i] * z})
        return {"score10": _rank10(self.ref_pred, total), "pred_bps": round(1e4 * total, 1), "steps": steps,
                "kind": "consensus"}

    def weights(self) -> list[dict]:
        w = 1e4 * self.beta[1:]
        return [{"feature": f, "label": LABELS[f], "weight_bps": w[i], "share": abs(w[i]) / np.abs(w).sum()}
                for i, f in enumerate(FEATURES)]


def validate(ev: pd.DataFrame, buckets: int = 5) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Out-of-sample buckets (all markets) and, per market, the spread top - bottom bucket."""
    ev = _ready(ev).reset_index(drop=True)
    oos = walk_forward(ev, ModelSpec("Consensus surprise", FEATURES), TARGET)
    oos["score10"] = oos.groupby("q")["pred"].rank(pct=True) * 10
    oos["bucket"] = pd.cut(oos["score10"], np.linspace(0, 10, buckets + 1), include_lowest=True)
    oos["market"] = ev.loc[oos["event"], "market"].to_numpy()

    def table(o):
        g = o.groupby("bucket", observed=True)["y"]
        return pd.DataFrame({
            "bucket": [f"{max(b.left, 0):.0f}–{b.right:.0f}" for b in g.mean().index],
            "mean_reaction_pct": (100 * g.mean()).round(2).to_numpy(),
            "share_positive_pct": (100 * g.apply(lambda s: (s > 0).mean())).round(1).to_numpy(),
            "n": g.size().to_numpy()})
    per = []
    for m, o in oos.groupby("market"):
        t = table(o)
        per.append({"market": m, "n": len(o), "top_pct": t.iloc[-1].mean_reaction_pct,
                    "bottom_pct": t.iloc[0].mean_reaction_pct, "since": str(o["q"].min())[:4]})
    return table(oos), pd.DataFrame(per)
