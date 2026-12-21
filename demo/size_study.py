"""Does the market price earnings news more slowly in mid caps than in the S&P 500?

Same out-of-sample test as `earnings-agent test`, run separately on each universe, for the
2-day reaction and for the tradable drift (days +2 to +20). Long-short net of 10 bps a leg.

    python demo/size_study.py data/events_sp500.csv data/events_midcaps.csv docs/size
"""
import sys
from pathlib import Path

import pandas as pd

from earnings_agent.cli import _load
from earnings_agent.evaluate import DEFAULT_MODELS, run

out = Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
models = [m for m in DEFAULT_MODELS if m.name in ("SUE only (baseline)", "SUE + text (dictionary)", "SUE + credit (XBRL)")]
rows = []
for label, path in (("S&P 500 (members since 2015)", sys.argv[1]), ("US mid caps ($2-12 bn)", sys.argv[2])):
    ev = _load(path)
    for target, window in (("car_reaction", "Days 0 to +1 (reaction)"), ("car_drift", "Days +2 to +20 (drift)")):
        res, _ = run(ev, target, models=models, n_perm=1000)
        for model, r in res.iterrows():
            rows.append({"universe": label, "window": window, "model": model, "events": int(ev[target].notna().sum()),
                         "firms": ev["ticker"].nunique(), **r.to_dict()})
tab = pd.DataFrame(rows)
tab.to_csv(out / "size_study.csv", index=False)
cols = [c for c in ("universe", "window", "model", "events", "mean_ic", "ic_t_nw", "ls_net_bps_per_q", "ls_t_nw", "cw_p_vs_sue") if c in tab]
print(tab[cols].round(3).to_string(index=False))
