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


def validate(ev: pd.DataFrame, buckets: int = 5, only: set | None = None) -> pd.DataFrame:
    """Out-of-sample check: walk-forward predictions turned into 0-10 scores within each
    quarter, then the average 2-day abnormal reaction per score bucket."""
    oos = walk_forward(ev, SPEC, TARGET)
    oos["score10"] = oos.groupby("q")["pred"].rank(pct=True) * 10
    # `only`: same model and same scores, results shown for one group of companies.
    if only is not None:
        oos = oos[oos["ticker"].isin(only)]
    oos["bucket"] = pd.cut(oos["score10"], np.linspace(0, 10, buckets + 1), include_lowest=True)
    g = oos.groupby("bucket", observed=True)["y"]
    return pd.DataFrame({
        "bucket": [f"{max(b.left, 0):.0f}–{b.right:.0f}" for b in g.mean().index],
        "mean_reaction_pct": (100 * g.mean()).round(2).to_numpy(),
        "share_positive_pct": (100 * g.apply(lambda s: (s > 0).mean())).round(1).to_numpy(),
        "n": g.size().to_numpy(),
    })


WEIGHT_LABELS = {
    "sue": "Surprise de bénéfice (SUE)",
    "lex_guidance": "Guidance",
    "lex_tone": "Ton du communiqué",
    "s_lex_tone": "Ton vs son historique",
    "s_lex_uncertainty": "Incertitude vs son historique",
}


def _bounds(train: pd.DataFrame) -> pd.DataFrame:
    """Same clipping and scaling as evaluate._prep, exposed so the website can show each step."""
    x = train[FEATURES].astype(float)
    lo, hi = x.quantile(0.01), x.quantile(0.99)
    xc = x.clip(lo, hi, axis=1)
    return pd.DataFrame({"lo": lo, "hi": hi, "mean": xc.mean(), "sd": xc.std().replace(0, 1)})


def decompose(scorer: "BotScorer", row: pd.Series) -> dict:
    """Step-by-step arithmetic of one score: raw value, clipped, in standard deviations,
    times the weight = contribution in basis points. A missing value counts as average (0)."""
    b = _bounds(scorer.train)
    steps, total = [], float(scorer.beta[0])
    for i, f in enumerate(FEATURES, start=1):
        v = row.get(f)
        v = None if v is None or pd.isna(v) else float(v)
        clipped = None if v is None else min(max(v, b.at[f, "lo"]), b.at[f, "hi"])
        z = 0.0 if clipped is None else (clipped - b.at[f, "mean"]) / b.at[f, "sd"]
        c = float(scorer.beta[i]) * z
        total += c
        steps.append({"feature": f, "label": WEIGHT_LABELS[f], "raw": v, "clipped": clipped, "z": z,
                      "weight_bps": 1e4 * float(scorer.beta[i]), "contrib_bps": 1e4 * c})
    return {"const_bps": 1e4 * float(scorer.beta[0]), "steps": steps, "pred_bps": 1e4 * total,
            "score10": _rank10(scorer.ref_pred, total)}


def method(scorer: "BotScorer") -> dict:
    """Everything the 'how the score works' page needs, computed from the same fit as the scores."""
    import statsmodels.api as sm

    tr = scorer.train
    b = _bounds(tr)
    xc = tr[FEATURES].astype(float).clip(b["lo"], b["hi"], axis=1)
    z = ((xc - b["mean"]) / b["sd"]).fillna(0)
    groups = np.column_stack([pd.factorize(pd.to_datetime(tr["day0"]))[0], pd.factorize(tr["ticker"])[0]])
    fit = sm.OLS(tr[TARGET].astype(float).to_numpy(), sm.add_constant(z.to_numpy())).fit(
        cov_type="cluster", cov_kwds={"groups": groups})
    w = 1e4 * scorer.beta[1:]
    share = np.abs(w) / np.abs(w).sum()
    y = tr[TARGET].astype(float)
    weights = []
    for i, f in enumerate(FEATURES):
        alone = np.corrcoef(xc[f].fillna(b.at[f, "mean"]), y)[0, 1]
        weights.append({"feature": f, "label": WEIGHT_LABELS[f], "weight_bps": w[i], "share": share[i],
                        "t": fit.tvalues[i + 1], "p": fit.pvalues[i + 1], "corr_alone": alone,
                        "lo": b.at[f, "lo"], "hi": b.at[f, "hi"], "mean": b.at[f, "mean"], "sd": b.at[f, "sd"],
                        "missing_share": float(tr[f].isna().mean())})
    sue_q = pd.qcut(tr["sue"], 5)
    by_sue = [{"lo": float(max(k.left, b.at["sue", "lo"])), "hi": float(min(k.right, b.at["sue", "hi"])),
               "mean_pct": 100 * float(v), "n": int(n)}
              for (k, v), n in zip(y.groupby(sue_q, observed=True).mean().items(), sue_q.value_counts(sort=False))]
    g = y.groupby(tr["lex_guidance"])
    by_guid = [{"guidance": int(k), "mean_pct": 100 * float(v), "n": int(n)}
               for (k, v), n in zip(g.mean().items(), g.size())]
    tone_q = pd.qcut(tr["s_lex_tone"], 5)
    by_stone = [{"lo": float(k.left), "hi": float(k.right), "mean_pct": 100 * float(v)}
                for k, v in y.groupby(tone_q, observed=True).mean().items()]
    return {"n_train": len(tr), "const_bps": 1e4 * float(scorer.beta[0]), "r2": float(fit.rsquared),
            "weights": weights, "by_sue": by_sue, "by_guidance": by_guid, "by_s_tone": by_stone,
            "pred_quantiles_bps": (1e4 * np.quantile(scorer.ref_pred, np.linspace(0, 1, 101))).round(2).tolist(),
            "mean_abs_move_pct": 100 * float(y.abs().mean())}
