"""Out-of-sample test: does the score predict the return?

Design choices, each one there to stop a common way of fooling yourself:
  * Walk-forward by calendar quarter. The model for quarter q is fitted only on events
    whose return window had fully closed before q started (no label overlap).
  * Every transform (winsorising, z-scoring) is fitted on the training window only.
  * The benchmark for R^2 is the training-window mean, not zero (Campbell-Thompson).
  * Inference uses quarterly cross-sections: one IC and one long-short return per quarter,
    so events announced the same week do not count as independent observations.
    t-stats are Newey-West (HAC) on that quarterly series.
  * A permutation test (scores shuffled within each quarter) gives a p-value that does not
    rely on normality.
  * Clark-West tests whether adding text features to SUE improves forecasts (nested models).
  * The long-short backtest is reported net of trading costs.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

from . import config


@dataclass
class ModelSpec:
    name: str
    features: list[str]


def _prep(train: pd.DataFrame, test: pd.DataFrame, feats: list[str]) -> tuple[np.ndarray, np.ndarray]:
    xtr, xte = train[feats].astype(float), test[feats].astype(float)
    lo, hi = xtr.quantile(0.01), xtr.quantile(0.99)
    xtr, xte = xtr.clip(lo, hi, axis=1), xte.clip(lo, hi, axis=1)
    mu, sd = xtr.mean(), xtr.std().replace(0, 1)
    ztr, zte = ((xtr - mu) / sd).fillna(0), ((xte - mu) / sd).fillna(0)
    return np.column_stack([np.ones(len(ztr)), ztr]), np.column_stack([np.ones(len(zte)), zte])


def walk_forward(ev: pd.DataFrame, spec: ModelSpec, target: str,
                 min_train: int = 150, gap_days: int = 40, refit: str = "Y") -> pd.DataFrame:
    """Expanding-window OLS, refitted every year ("Y") or quarter ("Q").
    Returns one row per test event, tagged with its calendar quarter for inference."""
    df = ev.dropna(subset=[target, "day0"]).copy()
    day0 = pd.to_datetime(df["day0"])
    df["q"] = pd.PeriodIndex(day0, freq="Q")
    df["fold"] = pd.PeriodIndex(day0, freq=refit)
    out = []
    for fold in sorted(df["fold"].unique()):
        q_start = fold.start_time
        train = df[pd.to_datetime(df["day0"]) + pd.Timedelta(days=gap_days) < q_start]
        test = df[df["fold"] == fold]
        if len(train) < min_train or len(test) < 6:
            continue
        xtr, xte = _prep(train, test, spec.features)
        beta, *_ = np.linalg.lstsq(xtr, train[target].to_numpy(), rcond=None)
        out.append(pd.DataFrame({
            "q": test["q"].to_numpy(), "event": test.index.to_numpy(), "ticker": test["ticker"].to_numpy(), "y": test[target].to_numpy(),
            "pred": xte @ beta, "bench": train[target].mean(),
        }))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def newey_west_t(x: pd.Series, lags: int | None = None) -> tuple[float, float]:
    x = pd.Series(x).dropna()
    if len(x) < 4:
        return float("nan"), float("nan")
    lags = lags if lags is not None else int(np.floor(4 * (len(x) / 100) ** (2 / 9)))
    fit = sm.OLS(x.to_numpy(), np.ones(len(x))).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return float(fit.tvalues[0]), float(fit.pvalues[0])


def quarterly_ic(oos: pd.DataFrame) -> pd.Series:
    return oos.groupby("q").apply(lambda g: stats.spearmanr(g["pred"], g["y"]).statistic, include_groups=False)


def long_short(oos: pd.DataFrame, cost_bps: float) -> pd.DataFrame:
    """Each quarter: long the top third of predicted returns, short the bottom third,
    equal weight. Cost: cost_bps round trip on each leg."""
    def one(g: pd.DataFrame) -> float:
        lo, hi = g["pred"].quantile([1 / 3, 2 / 3])
        return g.loc[g["pred"] >= hi, "y"].mean() - g.loc[g["pred"] <= lo, "y"].mean()
    gross = oos.groupby("q").apply(one, include_groups=False)
    # y is a log abnormal return; the spread of two of them is close enough to a simple return at these sizes
    return pd.DataFrame({"gross": gross, "net": gross - 2 * cost_bps / 1e4})


def permutation_pvalue(oos: pd.DataFrame, n: int = 2000, seed: int = 0) -> float:
    """Two-sided p-value of the mean quarterly IC, shuffling scores within each quarter."""
    rng = np.random.default_rng(seed)
    observed = quarterly_ic(oos).mean()
    null = np.zeros(n)
    groups = [g for _, g in oos.groupby("q")]
    for g in groups:
        # Spearman = Pearson on ranks; standardised ranks make it a dot product.
        rp = stats.rankdata(g["pred"]); ry = stats.rankdata(g["y"])
        rp = (rp - rp.mean()) / rp.std(); ry = (ry - ry.mean()) / ry.std()
        perms = rng.permuted(np.tile(rp, (n, 1)), axis=1)
        null += perms @ ry / len(ry)
    null /= len(groups)
    return float((np.sum(np.abs(null) >= abs(observed)) + 1) / (n + 1))


def clark_west(y: np.ndarray, small: np.ndarray, big: np.ndarray, q: pd.Series) -> tuple[float, float]:
    """Clark & West (2007) test of equal accuracy for nested models; one-sided, H1: big is better.
    The per-event statistic is averaged within quarter before the HAC t-test."""
    f = (y - small) ** 2 - ((y - big) ** 2 - (small - big) ** 2)
    per_q = pd.Series(f).groupby(q.to_numpy()).mean()
    t, _ = newey_west_t(per_q)
    return t, float(1 - stats.norm.cdf(t))


def summarise(oos: pd.DataFrame, cost_bps: float = config.COST_BPS, n_perm: int = 2000) -> dict:
    ic = quarterly_ic(oos)
    ls = long_short(oos, cost_bps)
    r2 = 1 - ((oos["y"] - oos["pred"]) ** 2).sum() / ((oos["y"] - oos["bench"]) ** 2).sum()
    ic_t, _ = newey_west_t(ic)
    ls_t, _ = newey_west_t(ls["net"])
    periods_per_year = 4  # one rebalance per quarter, holding ~1 month: conservative
    return {
        "events": len(oos), "quarters": ic.size,
        "oos_r2_%": 100 * r2,
        "mean_ic": ic.mean(), "ic_t_nw": ic_t, "ic_hit_%": 100 * (ic > 0).mean(),
        "perm_p": permutation_pvalue(oos, n=n_perm),
        "ls_net_bps_per_q": 1e4 * ls["net"].mean(), "ls_t_nw": ls_t,
        "ls_sharpe_ann": ls["net"].mean() / ls["net"].std() * np.sqrt(periods_per_year) if ls["net"].std() > 0 else np.nan,
    }


LEX = ["lex_tone", "s_lex_tone", "lex_guidance", "s_lex_uncertainty"]
CREDIT = ["cr_leverage", "cr_leverage_yoy", "cr_coverage", "cr_n_credit_alerts"]
LLM = ["llm_tone", "s_llm_tone", "llm_guidance", "s_llm_uncertainty", "llm_text_surprise", "llm_credit_net", "llm_red_flags"]

DEFAULT_MODELS = [
    ModelSpec("SUE only (baseline)", ["sue"]),
    ModelSpec("Text only (dictionary)", LEX),
    ModelSpec("SUE + text (dictionary)", ["sue", *LEX]),
    ModelSpec("SUE + credit (XBRL)", ["sue", *CREDIT]),
    ModelSpec("SUE + AI signals (LLM)", ["sue", *LLM]),
    ModelSpec("SUE + AI signals + credit", ["sue", *LLM, *CREDIT]),
]


def explain(ev: pd.DataFrame, target: str, features: list[str]) -> pd.DataFrame:
    """Full-sample panel regression, features in standard deviations, standard errors
    clustered two ways (announcement date and firm). Answers 'do the signals explain the
    move beyond SUE?' in sample; the walk-forward answers whether that holds out of sample."""
    feats = [f for f in features if f in ev.columns and ev[f].notna().any()]
    df = ev.dropna(subset=[target, "day0"]).copy()
    x = df[feats].astype(float)
    x = x.clip(x.quantile(0.01), x.quantile(0.99), axis=1)
    x = ((x - x.mean()) / x.std().replace(0, 1)).fillna(0)
    groups = np.column_stack([pd.factorize(pd.to_datetime(df["day0"]))[0], pd.factorize(df["ticker"])[0]])
    fit = sm.OLS(df[target].astype(float).to_numpy(), sm.add_constant(x.to_numpy())).fit(
        cov_type="cluster", cov_kwds={"groups": groups})
    tab = pd.DataFrame({"coef_bps_per_sd": 1e4 * fit.params, "t_2way": fit.tvalues, "p": fit.pvalues},
                       index=["const", *feats])
    tab.attrs["r2_%"], tab.attrs["n"] = 100 * fit.rsquared, int(fit.nobs)
    return tab


def run(ev: pd.DataFrame, target: str, models: list[ModelSpec] | None = None,
        after: str | None = None, n_perm: int = 2000, refit: str = "Y") -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Evaluate every model whose features exist. `after` keeps only test quarters after a
    date, e.g. the LLM's training cutoff, so its scores cannot be contaminated by memory."""
    models = [m for m in (models or DEFAULT_MODELS) if all(f in ev.columns and ev[f].notna().any() for f in m.features)]
    table, oos_all = [], {}
    for m in models:
        oos = walk_forward(ev, m, target, refit=refit)
        if after is not None and len(oos):
            oos = oos[oos["q"].apply(lambda p: p.start_time) >= pd.Timestamp(after)]
        if oos.empty:
            continue
        oos_all[m.name] = oos
        table.append({"model": m.name, **summarise(oos, n_perm=n_perm)})
    res = pd.DataFrame(table).set_index("model") if table else pd.DataFrame()

    # Does text add to SUE? Nested comparison on the events both models forecast.
    base = oos_all.get(DEFAULT_MODELS[0].name)
    if base is not None and not res.empty:
        res["cw_p_vs_sue"] = np.nan
        for name, oos in oos_all.items():
            if name == DEFAULT_MODELS[0].name or not set(DEFAULT_MODELS[0].features) <= set(next(m for m in models if m.name == name).features):
                continue
            j = base.merge(oos, on=["event", "q", "ticker", "y"], suffixes=("_s", "_b"))
            _, p = clark_west(j["y"].to_numpy(), j["pred_s"].to_numpy(), j["pred_b"].to_numpy(), j["q"])
            res.loc[name, "cw_p_vs_sue"] = p
    return res, oos_all
