"""Stage B of the website data: joins the market context (site_market.py), the event panel,
the bot score and the notes into one JSON per company plus an index.

    python demo/site_build.py RAW_DIR NOTES_JSON OUT_DIR
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from site_common import site_universe  # noqa: E402

from earnings_agent.cli import _load
from earnings_agent.dataset import add_changes
from earnings_agent.score import BotScorer, decompose, method, validate

RAW, NOTES, OUT = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
(OUT / "data").mkdir(parents=True, exist_ok=True)


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return None if math.isnan(o) or math.isinf(o) else round(float(o), 6)
    if isinstance(o, np.integer):
        return int(o)
    return o


ev = add_changes(_load("data/events.csv"))  # recomputed so a bad saved state cannot leak in
scorer = BotScorer.fit(ev)
ev["bot_pred"] = scorer.predict(ev)
ref = np.sort(scorer.ref_pred)
ev["bot10"] = np.round(10 * np.searchsorted(ref, ev["bot_pred"]) / len(ref), 1)
val = validate(ev)

px = pd.read_json(RAW / "_prices.json", orient="split")
px.index = pd.to_datetime(px.index)
notes = {r["ticker"]: r for r in json.loads(NOTES.read_text())}


def ret(s: pd.Series, days: int):
    s = s.dropna()
    if len(s) < 2:
        return None
    past = s[s.index <= s.index[-1] - pd.Timedelta(days=days)]
    return None if past.empty else s.iloc[-1] / past.iloc[-1] - 1


U = site_universe(ev)
UNIV = dict(zip(U.ticker, U.universe))
companies, peers_by_bench = [], {}
for t in U.ticker:
    f = RAW / f"{t}.json"
    if not f.exists():
        continue
    m = json.loads(f.read_text())
    t, bench = m["ticker"], m["benchmark"]
    e = ev[ev["ticker"] == t].sort_values("filed")
    if e.empty:
        continue
    last = e.iloc[-1]
    bot = scorer.score(last)
    bot["steps"] = decompose(scorer, last)["steps"]
    s = px[t].dropna() if t in px else pd.Series(dtype=float)
    spot = m.get("spot") or (float(s.iloc[-1]) if len(s) else None)

    # Earnings-move context: history of 2-day abnormal moves, ordinary daily volatility, options.
    moves = e.dropna(subset=["car_reaction"]).tail(12)
    hist_abs = float(moves["car_reaction"].abs().mean() * 100) if len(moves) else None
    daily_vol = float(s.pct_change().tail(60).std()) if len(s) > 60 else None
    imp = m.get("implied")
    earn_only = None
    if imp and daily_vol and m["next"].get("date"):
        # Straddle covers every session to expiry; remove the ordinary sessions' share.
        n_days = max(int(np.busday_count(pd.Timestamp.today().date(), pd.Timestamp(imp["expiry"]).date())), 1)
        total = imp["move_pct"] / 100 / 0.8  # straddle ~ 0.8 x sigma; back to a standard deviation
        rest = daily_vol ** 2 * max(n_days - 1, 0)
        earn_only = 0.8 * math.sqrt(max(total ** 2 - rest, 0)) * 100
        # Far from the date, the ordinary-volatility share swamps the event: no reliable estimate.
        if n_days > 30 or earn_only < 0.5:
            earn_only = None
        imp = {**imp, "sessions_to_expiry": n_days, "earnings_only_pct": None if earn_only is None else round(earn_only, 2)}

    a = m.get("analysts", {})
    tgt = (a.get("target") or {}).get("mean")
    nt = notes.get(t, {})
    d = {
        "ticker": t, "company": m["company"], "sector": m["sector"], "benchmark": bench, "spot": spot,
        "prices": {"dates": [f"{x:%Y-%m-%d}" for x in px.index],
                   "stock": px[t].round(3).tolist() if t in px else [],
                   "bench": px[bench].round(3).tolist(), "spy": px["SPY"].round(3).tolist()},
        "releases": [{"day0": f"{pd.Timestamp(r.day0):%Y-%m-%d}", "filed": f"{r.filed:%Y-%m-%d %H:%M}",
                      "url": r.url, "reaction_pct": None if pd.isna(r.car_reaction) else 100 * r.car_reaction,
                      "drift_pct": None if pd.isna(r.car_drift) else 100 * r.car_drift,
                      "sue": r.sue, "guidance": r.lex_guidance, "bot10": r.bot10}
                     for r in e.tail(16).itertuples()],
        "latest": {"filed": f"{last.filed:%Y-%m-%d %H:%M}", "url": last.url, "quarter_end": last.quarter_end,
                   "figures": nt.get("figures", []), "credit": nt.get("credit"), "tone": last.lex_tone,
                   "guidance": last.lex_guidance, "sue": last.sue, "bot": bot},
        "quarters": m["quarters"], "surprises": m["surprises"], "analysts": a,
        "next": {**m["next"], "implied": imp, "hist_abs_move_pct": hist_abs,
                 "daily_vol_pct": None if daily_vol is None else daily_vol * 100},
        "notes": {"free": f"notes/{t}.html", "ia": f"notes/{t}_ia.html" if nt.get("ai") else None},
    }
    (OUT / "data" / f"{t}.json").write_text(json.dumps(clean(d), separators=(",", ":"), default=str))
    peers_by_bench.setdefault(bench, []).append(t)
    companies.append({
        "ticker": t, "company": m["company"], "sector": m["sector"], "benchmark": bench, "spot": spot,
        "universe": UNIV.get(t), "_cap": (spot or 0) * 0,
        "chg_1d": ret(s, 1), "perf_1m": ret(s, 30), "perf_1y": ret(s, 365),
        "bot10": bot["score10"], "analyst10": a.get("score10"), "n_analysts": a.get("n"),
        "target_mean": tgt, "upside": (tgt / spot - 1) if tgt and spot else None,
        "next_date": m["next"].get("date"), "next_estimated": m["next"].get("estimated"),
        "implied_pct": (imp or {}).get("earnings_only_pct"), "hist_move_pct": hist_abs,
        "last_release": f"{last.filed:%Y-%m-%d}", "last_reaction_pct": None if pd.isna(last.car_reaction) else 100 * last.car_reaction,
        "ai_note": bool(nt.get("ai")),
        "spark": px[t].dropna().tail(120).iloc[::4].round(2).tolist() if t in px else [],
    })

# Peers: same SIC industry first, then the same sector ETF, at most 12.
by_sector = {}
for c in companies:
    by_sector.setdefault(c["sector"], []).append(c["ticker"])
for c in companies:
    c.pop("_cap", None)
    same = [p for p in by_sector[c["sector"]] if p != c["ticker"]]
    rest = [p for p in peers_by_bench[c["benchmark"]] if p != c["ticker"] and p not in same]
    c["peers"] = (same + rest)[:12]

index = {"generated": f"{pd.Timestamp.today():%Y-%m-%d}", "events": len(ev), "firms": ev["ticker"].nunique(),
         "since": f"{pd.to_datetime(ev['filed'], utc=True).min():%Y}",
         "validation": val.to_dict("records"), "companies": companies}
# Worked examples for the "how the score works" page: well-known names first, one high and one low.
FAMOUS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "JPM", "NKE", "KO", "MCD", "DIS", "NFLX",
          "WMT", "PG", "INTC", "AMD", "BA", "SBUX", "PEP", "V", "MA", "COST", "ORCL", "CRM", "PFE", "XOM"]
lasts = ev.sort_values("filed").groupby("ticker").tail(1).set_index("ticker")
pool = lasts[lasts.index.isin([c["ticker"] for c in companies])].dropna(subset=["sue", "s_lex_tone"])
fam = pool[pool.index.isin(FAMOUS)]
examples = []
# A high score followed by a rise and a low score followed by a fall: the page says separately
# how often that happens (validation), so the examples only illustrate the arithmetic.
src = fam if len(fam) >= 6 else pool
up, down = src[src["car_reaction"] > 0], src[src["car_reaction"] < 0]
for pick in [(up if len(up) else src)["bot_pred"].idxmax(), (down if len(down) else src)["bot_pred"].idxmin()]:
    r = lasts.loc[pick]
    name = next(c["company"] for c in companies if c["ticker"] == pick)
    examples.append({"ticker": pick, "company": name, "filed": f"{r.filed:%Y-%m-%d}", "url": r.url,
                     "reaction_pct": None if pd.isna(r.car_reaction) else 100 * r.car_reaction, **decompose(scorer, r)})
index["method"] = {**method(scorer), "examples": examples}
size_csv = Path("docs/size/size_study.csv")
if size_csv.exists():
    index["size_study"] = pd.read_csv(size_csv).to_dict("records")
(OUT / "data" / "index.json").write_text(json.dumps(clean(index), separators=(",", ":"), default=str))
print(len(companies), "companies;", val.to_string())
