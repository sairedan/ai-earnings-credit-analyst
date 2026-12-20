"""Write the results table and two charts that tell the story in one glance."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .evaluate import long_short  # noqa: E402

INK, MUTED, GRID = "#1f2328", "#6e7781", "#e6e8eb"
SERIES = ["#2f6fdf", "#d9822b", "#2e9e6a", "#a24fc2"]


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(GRID); ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8); ax.set_axisbelow(True)


def write(res: pd.DataFrame, oos: dict[str, pd.DataFrame], out_dir: Path, target: str, cost_bps: float) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = [out_dir / f"results_{target}.csv"]
    res.round(4).to_csv(paths[0])

    # 1. Cumulative long-short return, net of costs, one line per model.
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for color, (name, o) in zip(SERIES, oos.items()):
        ls = long_short(o, cost_bps)["net"]
        x = [p.start_time for p in ls.index]
        ax.plot(x, 100 * ls.cumsum(), color=color, linewidth=2, label=name)
    ax.axhline(0, color=MUTED, linewidth=0.8)
    ax.set_ylabel("cumulative return, % (net of costs)", color=MUTED, fontsize=9)
    ax.set_title(f"Long-short top vs bottom third, out of sample ({target})", color=INK, fontsize=11, loc="left")
    _style(ax); ax.legend(frameon=False, fontsize=8, labelcolor=INK)
    fig.tight_layout(); p = out_dir / f"long_short_{target}.png"; fig.savefig(p, dpi=150); plt.close(fig); paths.append(p)

    # 2. Average return by score quintile for the richest model: is it monotonic?
    name = res["mean_ic"].idxmax()
    o = oos[name].copy()
    o["quint"] = o.groupby("q")["pred"].transform(lambda s: pd.qcut(s.rank(method="first"), 5, labels=False) + 1)
    m = o.groupby("quint")["y"].agg(["mean", "sem"])
    fig, ax = plt.subplots(figsize=(6, 3.8))
    ax.bar(m.index, 100 * m["mean"], yerr=196 * m["sem"], color=SERIES[0], width=0.6,
           error_kw={"ecolor": MUTED, "elinewidth": 1, "capsize": 3})
    ax.axhline(0, color=MUTED, linewidth=0.8)
    ax.set_xticks(range(1, 6), ["1\nlowest", "2", "3", "4", "5\nhighest"])
    ax.set_xlabel("predicted-return quintile (out of sample)", color=MUTED, fontsize=9)
    ax.set_ylabel("mean abnormal return, %", color=MUTED, fontsize=9)
    ax.set_title(f"{name}: return by quintile, 95% CI", color=INK, fontsize=11, loc="left")
    _style(ax); fig.tight_layout()
    p = out_dir / f"quintiles_{target}.png"; fig.savefig(p, dpi=150); plt.close(fig); paths.append(p)
    return paths


def event_study_chart(ev: pd.DataFrame, out_dir: Path) -> Path | None:
    """Classic event-study picture: mean cumulative abnormal return from day -5 to +20,
    split by the guidance signal. Shows at a glance whether the move happens at once
    (days 0-1) or keeps going (days 2-20)."""
    days = [k for k in range(-5, 21) if f"ar_{k}" in ev.columns]
    if not days:
        return None
    gcol = "llm_guidance" if "llm_guidance" in ev.columns and ev["llm_guidance"].notna().any() else "lex_guidance"
    if gcol not in ev.columns:
        return None
    groups = {"guidance raised": ev[gcol] > 0, "no change / none": ev[gcol] == 0, "guidance lowered": ev[gcol] < 0}
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for color, (label, mask) in zip([SERIES[2], MUTED, "#cf222e"], groups.items()):
        sub = ev.loc[mask, [f"ar_{k}" for k in days]]
        if len(sub) < 10:
            continue
        cum = sub.fillna(0).cumsum(axis=1)
        m, se = cum.mean(), cum.std() / np.sqrt(len(cum))
        ax.plot(days, 100 * m.to_numpy(), color=color, linewidth=2, label=f"{label} (n={len(sub)})")
        ax.fill_between(days, 100 * (m - 1.96 * se).to_numpy(), 100 * (m + 1.96 * se).to_numpy(), color=color, alpha=0.12, linewidth=0)
    ax.axvline(-0.5, color=MUTED, linewidth=0.8, linestyle=":")
    ax.axvline(1.5, color=MUTED, linewidth=0.8, linestyle=":")
    ax.axhline(0, color=MUTED, linewidth=0.8)
    ax.set_xlabel("trading days from the release (day 0 = first session that can react)", color=MUTED, fontsize=9)
    ax.set_ylabel("cumulative abnormal return, %", color=MUTED, fontsize=9)
    ax.set_title("Event study: reaction at once, then drift?", color=INK, fontsize=11, loc="left")
    _style(ax); ax.legend(frameon=False, fontsize=8, labelcolor=INK)
    fig.tight_layout(); p = out_dir / "event_study.png"; fig.savefig(p, dpi=150); plt.close(fig)
    return p
