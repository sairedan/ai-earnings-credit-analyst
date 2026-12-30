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
from earnings_agent.credit import atypical
from earnings_agent.dataset import add_changes
from earnings_agent.prices import OWN_BENCHMARK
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
# The headline mixes large and mid caps, where the effect is not the same size: show each.
val_by = {"S&P 500": validate(ev, only=set(pd.read_csv("universe/sp500.csv")["ticker"])),
          "Moyennes capitalisations": validate(ev, only=set(pd.read_csv("universe/midcaps.csv")["ticker"]) - set(pd.read_csv("universe/sp500.csv")["ticker"]))}



def price_now(m: dict, closes: pd.Series) -> float | None:
    """The latest price known. A company's own file is refreshed every few days, the closes on
    every run: the price in the file counts only when it is more recent than the last close."""
    if m.get("spot") and len(closes) >= 8 and closes.iloc[-8:].nunique() == 1:
        return m["spot"]  # Yahoo repeats an old close (share back from a suspension)
    if len(closes) and (not m.get("spot") or f"{closes.index[-1]:%Y-%m-%d}" >= str(m.get("fetched"))[:10]):
        return float(closes.iloc[-1])
    return m.get("spot")


def after_split(m: dict, closes: pd.Series) -> dict:
    """A share split since the company's file was read: the closes are restated at once, the targets
    and per-share figures in the file are not. Restate them by the gap on the day of the file."""
    then = closes[closes.index <= pd.Timestamp(str(m.get("fetched"))[:10])] if m.get("fetched") else closes[:0]
    if not m.get("spot") or not len(then):
        return m
    k = float(then.iloc[-1]) / m["spot"]
    if 0.67 < k < 1.45:
        return m
    x = lambda d, names: {n: (v * k if n in names and isinstance(v, (int, float)) else v) for n, v in d.items()}  # noqa: E731
    a = m.get("analysts") or {}
    a = {**a, "target": x(a.get("target") or {}, ("current", "low", "mean", "median", "high")),
         "actions": [x(i, ("target", "prior_target")) for i in a.get("actions") or []]}
    return {**m, "spot": m["spot"] * k, "analysts": a,
            "surprises": [x(i, ("actual", "estimate")) for i in m.get("surprises") or []]}


px = pd.read_json(RAW / "_prices.json", orient="split")
px.index = pd.to_datetime(px.index)
notes = {r["ticker"]: r for r in json.loads(NOTES.read_text())}
# The latest reading of each release (notes are re-read whenever the rules change) wins over the
# panel's older reading; then the reviewed corrections in universe/overrides.csv win over both.
acc_row = {a: i for i, a in enumerate(ev["accession"].astype(str))}
for n in notes.values():
    i = acc_row.get(str(n.get("accession")))
    if i is not None and n.get("guidance") is not None:
        # Forecasts given without saying how they moved: unknown, so no effect on the score.
        ev.iat[i, ev.columns.get_loc("lex_guidance")] = np.nan if n.get("guidance_status") == "unread" else n["guidance"]
OVR = Path("universe/overrides.csv")
if OVR.exists():
    for o in pd.read_csv(OVR).itertuples():
        i = acc_row.get(str(o.accession))
        col = {"guidance": "lex_guidance"}.get(o.field, o.field)
        if col not in ev.columns:
            raise SystemExit(f"overrides.csv: unknown field {o.field!r}")
        if i is not None:
            ev.iat[i, ev.columns.get_loc(col)] = float(o.value)
ev["bot_pred"] = scorer.predict(ev)
ev["bot10"] = np.round(10 * np.searchsorted(ref, ev["bot_pred"]) / len(ref), 1)


def pct_move(car: float) -> float:
    """Abnormal returns are summed in logs (they add up over days); pages show the move in %,
    so a +0.70 log move is shown as +101 %, the compounded figure a reader would recompute."""
    return 100 * math.expm1(car)


def check_revenue(figures: list, m: dict, financial: bool, quarter_end=None, verified: bool = False) -> list:
    """Compare the revenue read from XBRL with Yahoo's own figure for the same quarter. A clear gap
    means one of the two is not total revenue: the line is withheld instead of shown."""
    if verified:  # someone has read the release: XBRL is right, Yahoo is not
        return figures
    quarters = m.get("quarters") or []
    lo, hi = (0.75, 1.3) if financial else (0.85, 1.18)
    out = []
    for f in figures:
        if f["metric"] == "revenue" and f.get("value") and (quarters or pd.notna(quarter_end)):
            # The quarter of the release: the chart's last quarter can be older.
            end = pd.Timestamp(quarter_end if pd.notna(quarter_end) else quarters[-1]["quarter"])
            other = [v for k, v in (m.get("y_revenue") or {}).items() if abs((pd.Timestamp(k) - end).days) <= 12]
            if other and other[0] and not lo <= f["value"] / other[0] <= hi:
                f = {**f, "value": None, "prior_year": None, "yoy": None, "doubt": {"xbrl": f["value"], "yahoo": other[0]}}
        out.append(f)
    return out


def ret(s: pd.Series, days: int):
    s = s.dropna()
    if len(s) < 2:
        return None
    past = s[s.index <= s.index[-1] - pd.Timedelta(days=days)]
    return None if past.empty else s.iloc[-1] / past.iloc[-1] - 1


_own = pd.read_csv("universe/not_financial.csv").dropna(subset=["sector"])
# Unusual debt ratios a person has checked against the accounts (code leverage, key = quarter end).
_rev = pd.read_csv("universe/reviewed.csv", dtype=str)
LEVERAGE_OK = set(zip(_rev[_rev["code"] == "leverage"]["ticker"], _rev[_rev["code"] == "leverage"]["key"]))
REVENUE_OK = set(zip(_rev[_rev["code"] == "revenue_mismatch"]["ticker"], _rev[_rev["code"] == "revenue_mismatch"]["key"]))
OWN_SECTOR = dict(zip(_own["ticker"], _own["sector"]))
U = site_universe(ev)
UNIV = dict(zip(U.ticker, U.universe))
companies, peers_by_bench = [], {}
for t in U.ticker:
    f = RAW / f"{t}.json"
    if not f.exists():
        continue
    m = json.loads(f.read_text())
    t = m["ticker"]
    bench = OWN_BENCHMARK.get(t, m["benchmark"])
    m["sector"] = OWN_SECTOR.get(t, m["sector"])
    e = ev[ev["ticker"] == t].sort_values("filed")
    if e.empty:
        continue
    last = e.iloc[-1]
    bot = scorer.score(last)
    bot["steps"] = decompose(scorer, last)["steps"]
    s = px[t].dropna() if t in px else pd.Series(dtype=float)
    m = after_split(m, s)
    spot = price_now(m, s)

    # Earnings-move context: history of 2-day abnormal moves, ordinary daily volatility, options.
    moves = e.dropna(subset=["car_reaction"]).tail(12)
    hist_abs = float(moves["car_reaction"].map(lambda v: abs(pct_move(v))).mean()) if len(moves) else None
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
    financial = nt.get("credit_status") == "financial"
    figures = check_revenue(nt.get("figures", []), m, financial,
                            last.quarter_end if pd.notna(last.quarter_end) else (nt.get("credit") or {}).get("period_end"),
                            verified=(t, str(last.accession)) in REVENUE_OK)
    cred = dict(nt.get("credit") or {}) or None
    if cred and atypical(cred.get("leverage"), cred.get("leverage_yoy")) and (t, str(cred.get("period_end"))[:10]) not in LEVERAGE_OK:
        cred.update(leverage_doubt=cred["leverage"], leverage=None, net_leverage=None)
    # A doubtful revenue figure is withheld from the quarterly chart too.
    quarters = m["quarters"]
    if any(f.get("doubt") for f in figures):
        quarters = quarters[:-1] + [{**quarters[-1], "revenue": None, "op_margin": None}]
    note_file = OUT / "notes" / f"{t}.html"
    if any(f.get("doubt") for f in figures) and note_file.exists():
        html = note_file.read_text()
        warning = '<p style="border:2px solid #c0143c;padding:8px"><b>Revenue under review:</b> the XBRL figure below does not match Yahoo Finance for the same quarter. Do not rely on it.</p>'
        if warning not in html:
            note_file.write_text(html.replace("<body>", "<body>" + warning, 1))
    d = {
        "ticker": t, "company": m["company"], "sector": m["sector"], "benchmark": bench, "spot": spot,
        "prices": {"dates": [f"{x:%Y-%m-%d}" for x in px.index],
                   "stock": px[t].round(3).tolist() if t in px else [],
                   "bench": px[bench].round(3).tolist(), "spy": px["SPY"].round(3).tolist()},
        "releases": [{"day0": f"{pd.Timestamp(r.day0):%Y-%m-%d}", "filed": f"{r.filed:%Y-%m-%d %H:%M}",
                      "url": r.url, "reaction_pct": None if pd.isna(r.car_reaction) else pct_move(r.car_reaction),
                      "drift_pct": None if pd.isna(r.car_drift) else pct_move(r.car_drift),
                      "sue": r.sue, "guidance": r.lex_guidance, "bot10": r.bot10}
                     # A release filed since the last close has no reaction day yet: it is the "latest" one,
                     # and joins the history once the market has traded on it.
                     for r in e[e["day0"].notna()].tail(16).itertuples()],
        "latest": {"filed": f"{last.filed:%Y-%m-%d %H:%M}", "url": last.url, "quarter_end": last.quarter_end,
                   "figures": figures, "credit": cred, "credit_status": nt.get("credit_status"), "tone": last.lex_tone,
                   "guidance": last.lex_guidance, "guidance_status": nt.get("guidance_status"), "sue": last.sue, "bot": bot,
                   "guidance_evidence": nt.get("guidance_evidence") or [], "forecasts": nt.get("forecasts") or [], "accession": last.accession},
        "quarters": quarters, "surprises": m["surprises"], "analysts": a,
        "industry": m.get("industry"), "market_cap": m.get("market_cap"), "multiples": m.get("multiples") or {},
        "sic": m.get("sic"), "financial": financial,
        "bank_ratios": {"equity_to_assets": m.get("equity_to_assets")} if financial else None,
        "p_ffo": m["market_cap"] / m["ffo_ttm"] if m.get("market_cap") and (m.get("ffo_ttm") or 0) > 0 else None,
        "next": {**m["next"], "implied": imp, "hist_abs_move_pct": hist_abs,
                 "daily_vol_pct": None if daily_vol is None else daily_vol * 100},
        "notes": {"free": f"notes/{t}.html", "ia": f"notes/{t}_ia.html" if nt.get("ai") else None},
    }
    (OUT / "data" / f"{t}.json").write_text(json.dumps(clean(d), separators=(",", ":"), default=str))
    peers_by_bench.setdefault(bench, []).append(t)
    companies.append({
        "ticker": t, "company": m["company"], "sector": m["sector"], "benchmark": bench, "spot": spot,
        "universe": UNIV.get(t), "industry": m.get("industry"), "cap": m.get("market_cap"),
        "pe": (m.get("multiples") or {}).get("pe"), "ev_ebitda": (m.get("multiples") or {}).get("ev_ebitda"),
        "pb": (m.get("multiples") or {}).get("pb"), "roe": (m.get("multiples") or {}).get("roe"),
        "chg_1d": ret(s, 1), "perf_1m": ret(s, 30), "perf_1y": ret(s, 365),
        "bot10": bot["score10"], "analyst10": a.get("score10"), "n_analysts": a.get("n"),
        "target_mean": tgt, "upside": (tgt / spot - 1) if tgt and spot else None,
        "next_date": m["next"].get("date"), "next_estimated": m["next"].get("estimated"),
        "implied_pct": (imp or {}).get("earnings_only_pct"), "hist_move_pct": hist_abs,
        "last_release": f"{last.filed:%Y-%m-%d}", "last_reaction_pct": None if pd.isna(last.car_reaction) else pct_move(last.car_reaction),
        "ai_note": bool(nt.get("ai")),
        "spark": px[t].dropna().tail(120).iloc[::4].round(2).tolist() if t in px else [],
    })

# ---------- World universe (no 8-K): consensus-surprise score ----------
world_val = world_markets = world_weights = None
WEV = Path("data/world_events.csv")
if WEV.exists() and (RAW / "_prices_world.json").exists():
    from earnings_agent.world_score import WorldScorer, validate as wvalidate

    wev = pd.read_csv(WEV)
    wscorer = WorldScorer.fit(wev)
    world_val, world_markets = wvalidate(wev)
    world_weights = wscorer.weights()
    wref = np.sort(wscorer.ref_pred)
    from earnings_agent.evaluate import _prep
    _, xall = _prep(wscorer.train, wev.assign(day0=pd.to_datetime(wev["day"])), ["surprise_px", "surprise_sue", "beat"])
    wev["bot10"] = np.round(10 * np.searchsorted(wref, xall @ wscorer.beta) / len(wref), 1)
    wpx = pd.read_json(RAW / "_prices_world.json", orient="split")
    wpx.index = pd.to_datetime(wpx.index)
    wu = pd.read_csv("universe/world.csv")
    for r in wu.itertuples():
        f = RAW / f"{r.ticker}.json"
        e = wev[wev["ticker"] == r.ticker].sort_values("when")
        if not f.exists() or r.ticker not in wpx:
            continue
        m = json.loads(f.read_text())
        t, bench = r.ticker, r.index
        last = e.iloc[-1] if len(e) else None
        # Yahoo stopped publishing a consensus for some firms years ago: an old release must not
        # be shown as the latest one.
        if last is not None and (pd.Timestamp.today() - pd.Timestamp(last.day)).days > 270:
            last = None
        bot = wscorer.score(last) if last is not None else {"score10": None, "pred_bps": None, "steps": [], "kind": "consensus"}
        s = wpx[t].dropna()
        cur_ = m.get("currency") or "USD"
        div = 100 if cur_ in ("ZAc", "GBp", "ILA") else 1
        s = s / div
        m = after_split(m, s * div)
        spot = price_now(m, s * div)
        spot = None if spot is None else spot / div
        cur_ = {"ZAc": "ZAR", "GBp": "GBP", "ILA": "ILS"}.get(cur_, cur_)
        moves = e.dropna(subset=["car"]).tail(12)
        hist_abs = float(moves["car"].abs().mean() * 100) if len(moves) else None
        daily_vol = float(s.pct_change().tail(60).std()) if len(s) > 60 else None
        # Price and accounts in different currencies (most ADRs): Yahoo's price-to-book and EV
        # ratios mix the two (Toyota shown at 17.7 times its book value), so they are left out.
        mult = dict(m.get("multiples") or {})
        fin = m.get("fin_currency")
        if not fin or fin != cur_:
            mult.pop("pb", None)
            mult.pop("ev_ebitda", None)
            # The dividend is in the accounts' currency, the price is not (TSMC at 8 %, JD at 26 %).
            mult.pop("dividend_yield", None)
        m["multiples"] = mult
        a = m.get("analysts") or {}
        tgt = (a.get("target") or {}).get("mean")
        # One or two analysts with a target several times the price: not a consensus, often a unit error.
        if tgt and spot and (a.get("n") or 0) < 3 and tgt / div > 4 * spot:
            a, tgt = {**a, "target": {}}, None
        if tgt and div != 1:
            a = {**a, "target": {k: (v / div if isinstance(v, (int, float)) else v) for k, v in (a.get("target") or {}).items()}}
            tgt = tgt / div
        bpx = wpx[bench] if bench in wpx else wpx[t] * np.nan
        d = {
            "ticker": t, "company": m.get("company") or r.company, "sector": m.get("sector") or "Autre", "kind": "world",
            "market": r.market, "currency": cur_, "benchmark": bench, "spot": spot,
            "fin_currency": m.get("fin_currency"), "balance": m.get("balance") or None,
            "prices": {"dates": [f"{x:%Y-%m-%d}" for x in wpx.index], "stock": (wpx[t] / div).round(4).tolist(),
                       "bench": bpx.round(3).tolist(), "spy": wpx["SPY"].round(3).tolist() if "SPY" in wpx else []},
            "releases": [{"day0": x.day, "filed": x.day, "url": None, "reaction_pct": None if pd.isna(x.car) else 100 * x.car,
                          "drift_pct": None, "sue": x.surprise_sue, "guidance": None, "bot10": x.bot10,
                          "eps": x.eps, "est": x.est} for x in e.tail(16).itertuples()],
            "latest": {"kind": "consensus", "filed": None if last is None else last.day, "url": None,
                       "eps": None if last is None else last.eps, "est": None if last is None else last.est,
                       "surprise_px": None if last is None or cur_ == "ZAR" else last.surprise_px, "bot": bot, "figures": [], "credit": None},
            "quarters": m.get("quarters") or [], "surprises": m.get("surprises") or [], "analysts": a,
            "next": {**(m.get("next") or {}), "implied": None, "hist_abs_move_pct": hist_abs,
                     "daily_vol_pct": None if daily_vol is None else daily_vol * 100},
            "industry": m.get("industry"), "market_cap": m.get("market_cap"), "multiples": m.get("multiples") or {},
            "financial": m.get("sector") == "Finance" and m.get("industry") not in ("Financial Data & Stock Exchanges", "Insurance Brokers"),
            "notes": {"free": None, "ia": None},
        }
        (OUT / "data" / f"{t}.json").write_text(json.dumps(clean(d), separators=(",", ":"), default=str))
        peers_by_bench.setdefault(bench, []).append(t)
        companies.append({
            "ticker": t, "company": d["company"], "sector": d["sector"], "benchmark": bench, "spot": spot,
            "universe": r.market, "currency": cur_, "kind": "world", "industry": m.get("industry"), "cap": m.get("market_cap"),
            "pe": (m.get("multiples") or {}).get("pe"), "ev_ebitda": (m.get("multiples") or {}).get("ev_ebitda"),
            "pb": (m.get("multiples") or {}).get("pb"), "roe": (m.get("multiples") or {}).get("roe"),
            "chg_1d": ret(s, 1), "perf_1m": ret(s, 30), "perf_1y": ret(s, 365),
            "bot10": bot["score10"], "analyst10": a.get("score10"), "n_analysts": a.get("n"),
            "target_mean": tgt, "upside": (tgt / spot - 1) if tgt and spot else None,
            "next_date": (m.get("next") or {}).get("date"), "next_estimated": (m.get("next") or {}).get("estimated"),
            "implied_pct": None, "hist_move_pct": hist_abs, "last_release": None if last is None else last.day,
            "last_reaction_pct": None if last is None or pd.isna(last.car) else 100 * last.car, "ai_note": False,
            "spark": s.tail(120).iloc[::4].round(2).tolist(),
        })

# One company listed twice published its results once, so it gets one verdict: the score of the US
# filing when there is one, otherwise of the listing most analysts follow.
rows_by = {c["ticker"]: c for c in companies}
dual = Path("universe/dual_listings.csv")
for _, g in (pd.read_csv(dual).groupby("group") if dual.exists() else []):
    ts = [t for t in g["ticker"] if t in rows_by and rows_by[t].get("last_release")]
    if len(ts) < 2:
        continue
    main = max(ts, key=lambda t: (rows_by[t].get("kind") != "world", rows_by[t].get("n_analysts") or 0))
    src = json.loads((OUT / "data" / f"{main}.json").read_text())
    for t in ts:
        if t == main or abs((pd.Timestamp(rows_by[t]["last_release"]) - pd.Timestamp(rows_by[main]["last_release"])).days) > 45:
            continue
        d = json.loads((OUT / "data" / f"{t}.json").read_text())
        d["latest"]["bot"] = src["latest"]["bot"]
        d["latest"]["bot_from"] = {"ticker": main, "company": src["company"], "filed": src["latest"]["filed"]}
        # The history chart ends on the same verdict as the headline.
        if d["releases"] and abs((pd.Timestamp(d["releases"][-1]["day0"]) - pd.Timestamp(rows_by[t]["last_release"])).days) <= 5:
            d["releases"][-1]["bot10"] = src["latest"]["bot"]["score10"]
        (OUT / "data" / f"{t}.json").write_text(json.dumps(d, separators=(",", ":"), default=str))
        rows_by[t]["bot10"] = rows_by[main]["bot10"]
        rows_by[t]["bot_from"] = main


def by_size(c, others):
    """Closest in market value first (a ratio of 2 is as far either way)."""
    def gap(p):
        a, b = c.get("cap"), rows_by[p].get("cap")
        return abs(math.log(a / b)) if a and b and a > 0 and b > 0 else 99.0
    return sorted(others, key=lambda p: (gap(p), p))


# Peers: same industry closest in size first, then the same sector. World companies are compared
# within their own market, where market values are in the same currency.
def place(c):
    return c["universe"] if c.get("kind") == "world" else False


# Businesses no industry code describes (AI data centres) are listed by hand and compared first.
own_peers = pd.read_csv("universe/peer_groups.csv").groupby("group")["ticker"].apply(list).to_dict()
own_group = {t: ts for ts in own_peers.values() for t in ts}
by_industry, by_sector = {}, {}
for c in companies:
    by_sector.setdefault((c["sector"], place(c)), []).append(c["ticker"])
    if c.get("industry"):
        by_industry.setdefault((c["industry"], place(c)), []).append(c["ticker"])
for c in companies:
    if c["ticker"] in own_group:
        c["peers"] = by_size(c, [p for p in own_group[c["ticker"]] if p != c["ticker"] and p in rows_by])
        continue
    same = by_size(c, [p for p in by_industry.get((c.get("industry"), place(c)), []) if p != c["ticker"]])[:8]
    if len(same) < 8:
        rest = [p for p in by_sector[(c["sector"], place(c))] if p != c["ticker"] and p not in same]
        same += by_size(c, rest)[:8 - len(same)]
    if len(same) < 8 and c.get("kind") != "world":
        # A narrow SEC industry (Apple: "electronic computers") holds two names: widen to the sector.
        wide = [p for p in peers_by_bench[c["benchmark"]] if p != c["ticker"] and p not in same and rows_by[p].get("kind") != "world"]
        same += by_size(c, wide)[:8 - len(same)]
    c["peers"] = same

index = {"generated": f"{pd.Timestamp.today():%Y-%m-%d}", "events": len(ev), "firms": ev["ticker"].nunique(),
         "since": f"{pd.to_datetime(ev['filed'], utc=True).min():%Y}",
         "validation": val.to_dict("records"), "companies": companies,
         "validation_by": {k: v.to_dict("records") for k, v in val_by.items()}}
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
                     "reaction_pct": None if pd.isna(r.car_reaction) else pct_move(r.car_reaction), **decompose(scorer, r)})
index["method"] = {**method(scorer), "examples": examples}
if world_val is not None:
    index["world"] = {"validation": world_val.to_dict("records"), "markets": world_markets.to_dict("records"),
                      "weights": world_weights, "events": int(wev["car"].notna().sum()), "firms": int(wev["ticker"].nunique())}
size_csv = Path("docs/size/size_study.csv")
if size_csv.exists():
    index["size_study"] = pd.read_csv(size_csv).to_dict("records")
(OUT / "data" / "index.json").write_text(json.dumps(clean(index), separators=(",", ":"), default=str))
print(len(companies), "companies;", val.to_string())
