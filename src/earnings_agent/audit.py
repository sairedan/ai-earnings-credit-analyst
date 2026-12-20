"""Measure the extractor's error rate, the number a recruiter will ask for.

Two levels:
  * Automatic: share of extracted GAAP figures that match XBRL, and share of items whose
    quote is not in the filing. Runs on every release, no human needed.
  * Human: `audit sample` writes a CSV of N releases x every extracted item, with the source
    link. You mark each row correct / wrong in the `human_ok` column (1/0), then
    `audit score` reports accuracy overall and by item type, plus how often the automatic
    check agreed with you (a mismatch flag that you confirm is a caught error).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import analyst


def sample(tickers: list[str], n: int, out: Path, seed: int = 0, per_ticker: int = 3) -> Path:
    rng = np.random.default_rng(seed)
    rows = []
    picks: list[tuple[str, str]] = []
    for t in tickers:
        _, f = analyst.releases(t)
        f = f.tail(12)  # recent releases: XBRL exists for them
        for acc in rng.choice(f["accessionNumber"].to_numpy(), size=min(per_ticker, len(f)), replace=False):
            picks.append((t, acc))
    rng.shuffle(picks)
    for t, acc in picks[:n]:
        r = analyst.analyse(t, acc)
        for c in r.checks:
            rows.append({"ticker": t, "accession": acc, "release_url": r.release_url, **c.as_dict(), "human_ok": ""})
    out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out, index=False)
    return out


def score(path: Path) -> dict:
    d = pd.read_csv(path)
    auto_figs = d[(d["kind"] == "figure") & d["status"].isin(["verified", "mismatch"])]
    res = {
        "releases": int(d["accession"].nunique()), "items": len(d),
        "auto_figures_match_xbrl_%": 100 * (auto_figs["status"] == "verified").mean() if len(auto_figs) else np.nan,
        "auto_items_quote_not_found_%": 100 * (d["status"] == "quote_not_found").mean(),
    }
    h = d[d["human_ok"].astype(str).isin(["0", "1", "0.0", "1.0"])].copy()
    if len(h):
        h["ok"] = h["human_ok"].astype(float).astype(int)
        res["human_labelled"] = len(h)
        res["human_accuracy_%"] = 100 * h["ok"].mean()
        res["human_accuracy_by_kind_%"] = (100 * h.groupby("kind")["ok"].mean()).round(1).to_dict()
        flagged = h["status"].isin(["mismatch", "quote_not_found"])
        wrong = h["ok"] == 0
        res["errors_caught_by_auto_check_%"] = 100 * (flagged & wrong).sum() / max(wrong.sum(), 1)
        res["false_alarms_%"] = 100 * (flagged & ~wrong).sum() / max(flagged.sum(), 1)
        # What a reader of the note sees: only items that passed the checks.
        shown = h[~flagged]
        res["accuracy_of_items_shown_in_note_%"] = 100 * shown["ok"].mean() if len(shown) else np.nan
    return res


def print_score(path: Path) -> None:
    print(json.dumps(score(path), indent=1, default=float))
