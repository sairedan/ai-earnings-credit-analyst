"""Turn results/ and data/events.csv into the JSON files the online dashboard reads.
Each file is {rows, meta}; meta carries this script so readers can check how rows were made."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(__file__).resolve().parents[1]
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
code = Path(__file__).read_text()
ev = pd.read_csv(root / "data" / "events.csv")


def dump(name, rows, inputs):
    df = pd.DataFrame(rows)
    df.columns = [c.replace("_%", "_pct") for c in df.columns]
    rows = json.loads(df.to_json(orient="records"))  # NaN -> null
    meta = [{"label": "dashboard_data.py", "value": code, "type": "code", "lang": "python"},
            {"label": "Input", "value": inputs}]
    (out / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": meta}))


labels = {"car_reaction": "Days 0 to +1 (reaction)", "car_drift": "Days +2 to +20 (drift)"}
oos = []
for t, lab in labels.items():
    r = pd.read_csv(root / "results" / f"results_{t}.csv")
    r.insert(0, "window", lab)
    oos.append(r)
dump("oos_results", pd.concat(oos), "results/results_car_reaction.csv, results/results_car_drift.csv")

ex = []
for t, lab in labels.items():
    r = pd.read_csv(root / "results" / f"explain_{t}.csv").rename(columns={"Unnamed: 0": "feature"})
    r.insert(0, "window", lab)
    ex.append(r[r["feature"] != "const"])
dump("explain", pd.concat(ex), "results/explain_*.csv")

g = np.sign(ev["lex_guidance"]).map({1.0: "Guidance raised", 0.0: "No change / none", -1.0: "Guidance lowered"})
days = list(range(-5, 21))
rows = []
for name, sub in ev.groupby(g):
    cum = sub[[f"ar_{d}" for d in days]].fillna(0).cumsum(axis=1) * 100
    m, se = cum.mean(), cum.std() / np.sqrt(len(cum))
    for d in days:
        rows.append({"group": name, "day": d, "car_pct": m[f"ar_{d}"], "lo": m[f"ar_{d}"] - 1.96 * se[f"ar_{d}"],
                     "hi": m[f"ar_{d}"] + 1.96 * se[f"ar_{d}"], "n": len(sub)})
dump("event_path", rows, "data/events.csv (ar_-5 .. ar_20, lex_guidance)")

day0 = pd.to_datetime(ev["day0"])
oo = pd.read_csv(root / "results" / "results_car_reaction.csv").iloc[0]
dump("panel", [{"events": len(ev), "companies": ev["ticker"].nunique(), "first": day0.min().strftime("%Y-%m-%d"),
                "last": day0.max().strftime("%Y-%m-%d"), "oos_events": int(oo["events"]), "oos_quarters": int(oo["quarters"]),
                "guidance_raised": int((ev["lex_guidance"] > 0).sum()), "guidance_lowered": int((ev["lex_guidance"] < 0).sum())}],
     "data/events.csv, results/results_car_reaction.csv")

n = json.loads((root / "results" / "note_MSFT_20261028.json").read_text())
c = n["credit"]
dump("msft_credit", [
    {"metric": "Total debt ($bn)", "value": c["debt"] / 1e9}, {"metric": "Cash + short-term investments ($bn)", "value": c["cash"] / 1e9},
    {"metric": "Net debt ($bn)", "value": c["net_debt"] / 1e9}, {"metric": "EBITDA, last 12 months ($bn)", "value": c["ebitda_ttm"] / 1e9},
    {"metric": "Debt / EBITDA (x)", "value": c["leverage"]}, {"metric": "Interest coverage (x)", "value": c["coverage"]},
    {"metric": "Debt due within 12 months ($bn)", "value": c["debt_due_12m"] / 1e9}],
    f"results/note_MSFT_20261028.json (XBRL, quarter ended {n['quarter_end'][:10]}, release {n['release_url']})")
