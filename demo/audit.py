"""Quality control of every company page, run after site_build.py on each update.

    python demo/audit.py SITE_DIR NOTES_JSON STATE_DIR

Writes SITE/data/audit.json (read by the pages) and STATE/audit.json (kept for review).
Levels:
  block   the data is clearly wrong or unverifiable: the page hides the bot score until fixed.
  check   unusual but possibly right: listed for human review (universe/reviewed.csv clears it).
Corrections made after review go in universe/overrides.csv and are applied by site_build.py.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SITE, NOTES, STATE = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
idx = json.loads((SITE / "data" / "index.json").read_text())
notes = {r["ticker"]: r for r in json.loads(NOTES.read_text())} if NOTES.exists() else {}
reviewed = pd.read_csv("universe/reviewed.csv") if Path("universe/reviewed.csv").exists() else pd.DataFrame(columns=["ticker", "key", "code"])
ok = {(r.ticker, "" if pd.isna(r.key) else str(r.key), r.code) for r in reviewed.itertuples()}
overrides = pd.read_csv("universe/overrides.csv") if Path("universe/overrides.csv").exists() else pd.DataFrame(columns=["accession"])
overridden = set(overrides["accession"].astype(str))
today = pd.Timestamp.today().normalize()


def split_near(t, day):
    """Yahoo's own split record: a jump on a split date that the prices did not absorb."""
    try:
        import yfinance as yf
        sp = yf.Ticker(t.replace('.', '-') if t.endswith(('.A', '.B')) else t).splits
    except Exception:  # noqa: BLE001 - unknown: keep the flag
        return True
    if sp is None or not len(sp):
        return False
    idx = pd.to_datetime(sp.index).tz_localize(None).normalize()
    return bool((abs((idx - day).days) <= 3).any())
flags = []


def flag(t, key, level, code, msg):
    if (t, str(key), code) not in ok:
        flags.append({"ticker": t, "key": str(key), "level": level, "code": code, "message": msg})


for c in idx["companies"]:
    t = c["ticker"]
    f = SITE / "data" / f"{t}.json"
    if not f.exists():
        flag(t, "", "block", "missing_page", "Fiche introuvable")
        continue
    d = json.loads(f.read_text())
    L, key = d["latest"], d["latest"].get("filed")
    cr = L.get("credit") or {}
    if cr.get("leverage_doubt"):
        flag(t, str(cr.get("period_end"))[:10], "check", "leverage", f"Dette / EBITDA de {cr['leverage_doubt']:.0f}x : ratio masqué, EBITDA à vérifier")
    if not c.get("company"):
        flag(t, "", "check", "no_name", "Nom de société vide")
    if len(d["prices"]["stock"]) != len(d["prices"]["dates"]):
        d["prices"]["stock"] = [np.nan] * len(d["prices"]["dates"])   # no price series yet: flagged below
    # Prices: present, recent, no impossible jumps (unadjusted split, bad tick).
    s = pd.Series(d["prices"]["stock"], index=pd.to_datetime(d["prices"]["dates"]), dtype=float).dropna()
    bser = pd.Series(d["prices"].get("bench") or [np.nan] * len(d["prices"]["dates"]), index=pd.to_datetime(d["prices"]["dates"]), dtype=float).dropna()
    if len(s) < 20:
        flag(t, "", "block", "no_prices", "Moins de 20 cours disponibles")
    else:
        r = s.pct_change().dropna()
        # A split left unadjusted moves the price by an exact ratio (x2, x3, /2, /10...) and does
        # not come back. Real jumps (biotech, takeovers) rarely land on those ratios.
        ratios = np.array([2, 3, 4, 5, 8, 10, 15, 20, 1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 8, 1 / 10, 1 / 15, 1 / 20])
        for day, v in r[r.abs() > 0.4].items():
            if np.min(np.abs(np.log(1 + v) - np.log(ratios))) < 0.02 and split_near(t, day):
                flag(t, f"{day:%Y-%m-%d}", "block", "split_suspect", f"Variation de {v:+.0%} le {day:%Y-%m-%d}, ratio typique d'une division d'action non ajustée")
        if s.iloc[-8:].nunique() == 1:
            flag(t, "", "block", "flat_prices", "Cours identique depuis au moins 8 séances : titre suspendu ou donnée figée")
        if (today - s.index[-1]).days > 7:
            flag(t, "", "check", "stale_prices", f"Dernier cours au {s.index[-1]:%Y-%m-%d}")
        if d.get("spot") and abs(d["spot"] / s.iloc[-1] - 1) > 0.15:
            flag(t, "", "check", "spot_mismatch", f"Cours affiché {d['spot']:.2f} contre dernière clôture {s.iloc[-1]:.2f}")
    # Latest release and its reading.
    if key and (today - pd.Timestamp(key[:10])).days > 270:
        flag(t, key, "check", "old_release", f"Dernière publication le {key[:10]}, plus de 200 jours")
    rels = d.get("releases") or []
    for rr in rels[-4:]:
        # A big reaction must show in the price series around the release (same sign, similar size).
        if rr.get("reaction_pct") is not None and abs(rr["reaction_pct"]) > 15 and len(s) > 5:
            d0 = pd.Timestamp(rr["day0"])
            before, after = s[s.index < d0], s[s.index >= d0]
            if len(before) and len(after) >= 2:
                raw = 100 * (after.iloc[1] / before.iloc[-1] - 1)
                bb, ba = bser[bser.index <= before.index[-1]], bser[bser.index <= after.index[1]]
                if len(bb) and len(ba):
                    raw -= 100 * (ba.iloc[-1] / bb.iloc[-1] - 1)
                if abs(raw - rr["reaction_pct"]) > max(6, 0.35 * abs(rr["reaction_pct"])):
                    flag(t, rr["day0"], "check", "reaction_mismatch", f"Réaction affichée {rr['reaction_pct']:+.1f} % mais cours net de l'indice {raw:+.1f} % sur la même fenêtre")
    if L.get("kind") == "consensus":
        if L.get("surprise_px") is not None and abs(L["surprise_px"]) > 0.2:
            flag(t, key, "block", "eps_units", f"Surprise de {L['surprise_px']:.0%} du cours : unité ou devise probablement différente")
    else:
        n = notes.get(t, {})
        ev = n.get("guidance_evidence") or []
        kinds = {e["kind"] for e in ev}
        acc = n.get("accession")
        if acc and acc not in overridden:
            if "raise" in kinds and ("lower" in kinds or "withdraw" in kinds):
                flag(t, acc, "check", "guidance_conflict", "Le communiqué contient à la fois une hausse et une baisse de prévisions : lecture à confirmer")
            if L.get("guidance") is not None and n.get("guidance") is not None and int(L["guidance"]) != int(n["guidance"]):
                flag(t, acc, "block", "guidance_stale", f"Guidance du panel ({L['guidance']}) différente de la lecture actuelle ({n['guidance']})")
        for fig in L.get("figures") or []:
            if fig.get("doubt"):
                flag(t, key, "check", "revenue_mismatch", f"Chiffre d'affaires XBRL {fig['doubt']['xbrl']:.3g} contre {fig['doubt']['yahoo']:.3g} chez Yahoo : ligne retirée de la fiche")
            # Large changes from a small base are normal; a factor near 1,000 is a units mix-up.
            if fig.get("value") and fig.get("prior_year"):
                k = abs(fig["value"] / fig["prior_year"])
                if 700 < k < 1400 or 1 / 1400 < k < 1 / 700:
                    flag(t, key, "block", "xbrl_units", f"{fig['label']} : rapport de {k:.0f} avec l'an dernier, unité probablement différente (milliers / unités)")
    # Analysts and calendar.
    a = d.get("analysts") or {}
    if a.get("score10") is not None and not 0 <= a["score10"] <= 10:
        flag(t, "", "block", "analyst_range", f"Note analystes hors échelle : {a['score10']}")
    up = c.get("upside")
    if up is not None and (up > 3 or up < -0.9):
        flag(t, "", "check", "target_outlier", f"Objectif de cours à {up:+.0%} du cours : devise ou unité ?")
    nx = (d.get("next") or {}).get("date")
    if nx and (today - pd.Timestamp(nx)).days > 3 and (not key or pd.Timestamp(key[:10]) < pd.Timestamp(nx)):
        flag(t, nx, "check", "next_date_past", f"Prochaine date ({nx}) dépassée sans nouvelle publication enregistrée")
    if c.get("bot10") is None and L.get("filed"):
        flag(t, key, "check", "no_score", "Pas de note malgré une publication")

# Coverage: every company we promise must have a page.
have = {c["ticker"] for c in idx["companies"]}
world = pd.read_csv("universe/world.csv")["ticker"]
sp = pd.read_csv("universe/sp500.csv")
for t in list(world) + list(sp[sp["end"].isna()]["ticker"]) + list(pd.read_csv("universe/us_large.csv").query("end != end")["ticker"]):
    if t not in have:
        flag(t, "", "check", "missing_company", "Société de la liste sans fiche sur le site")
# A page that was on the site at the last update and is not any more.
if (STATE / "audit.json").exists():
    promised = set(world) | {t for n in ("sp500", "midcaps", "us_large") for t in pd.read_csv(f"universe/{n}.csv").query("end != end")["ticker"]}
    for t in sorted((set(json.loads((STATE / "audit.json").read_text()).get("listed", [])) & promised) - have):
        flag(t, "", "block", "page_lost", "Fiche présente à la mise à jour précédente, absente aujourd'hui")
# A collection that fails for many companies at once must not pass unnoticed.
empty = []
for c in idx["companies"]:
    f = SITE / "data" / f"{c['ticker']}.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    if d.get("kind") == "world" and not d.get("fin_currency"):
        empty.append(c["ticker"])
for t in empty:
    flag(t, "", "check", "profile_missing", "Profil société non récupéré : consensus, secteur et devise absents")
# Accounting sanity on the latest US release.
for t, n in notes.items():
    figs = {x["metric"]: x for x in n.get("figures") or []}
    e, ni = (figs.get("eps_diluted") or {}).get("yoy"), (figs.get("net_income") or {}).get("yoy")
    # EPS and net income move together unless the share count changed a lot: usually a split.
    # Unless both quarters' EPS equal the income of common shares over the diluted share count.
    if e is not None and ni is not None and not figs["eps_diluted"].get("ties") and abs((1 + e) / (1 + ni) - 1) > 0.5:
        flag(t, n.get("accession", ""), "block", "eps_ni_gap",
             f"Bénéfice par action {e:+.0%} alors que le résultat net fait {ni:+.0%} : nombre d'actions à vérifier")

    # The sentences say one thing and the ranges, compared with the last release, the opposite.
    moves = {f["status"] for f in n.get("forecasts") or [] if f["period"].startswith("FY") and f["metric"] in ("revenue", "eps_adjusted", "eps")} - {"new", "kept"}
    # A reading corrected by hand (universe/overrides.csv) has been settled.
    if n.get("accession") not in overridden and n.get("guidance") in (1, -1) and moves == ({"lowered"} if n["guidance"] == 1 else {"raised"}):
        flag(t, n.get("accession", ""), "check", "guidance_numbers", "Guidance lue dans les phrases contraire aux fourchettes chiffrées du communiqué")

# Completeness. The checks above test what a page shows; these test what it should show and does not.
# 1. Per market: a field missing on many pages at once is a failed collection, not a quiet source.
# 2. Per company: a field that was there once and is gone is a loss, flagged until it comes back.
FIELDS = {"analysts": "note des analystes", "target": "objectif de cours", "sector": "secteur",
          "quarters": "comptes trimestriels", "prices": "cours", "multiples": "ratios de valorisation"}
have_now, per_market = {k: set() for k in FIELDS}, {}
for c in idx["companies"]:
    f = SITE / "data" / f"{c['ticker']}.json"
    d = json.loads(f.read_text()) if f.exists() else {}
    a = d.get("analysts") or {}
    got = {"analysts": a.get("score10") is not None, "target": bool((a.get("target") or {}).get("mean")),
           "sector": d.get("sector") not in (None, "", "Autre"), "quarters": bool(d.get("quarters")),
           "prices": any(v is not None for v in (d.get("prices") or {}).get("stock", [])),
           "multiples": any(v is not None for v in (d.get("multiples") or {}).values())}
    m = per_market.setdefault(d.get("market") or "US", {"n": 0, **{k: 0 for k in FIELDS}})
    m["n"] += 1
    for k, ok_ in got.items():
        if ok_:
            have_now[k].add(c["ticker"])
        else:
            m[k] += 1
for market, m in per_market.items():
    for k, label in FIELDS.items():
        if m["n"] >= 10 and m[k] / m["n"] > 0.25:
            flag(f"Marché {market}", k, "check", "coverage_low", f"{label} : absent sur {m[k]} fiches sur {m['n']}, collecte à vérifier")
# A company listed as financial loses its debt ratios: its industry must say it lends, insures or
# manages money, or it belongs in universe/not_financial.csv.
LENDERS = ("Banks", "Insurance - ", "Credit Services", "Mortgage", "REIT - Mortgage", "Asset Management", "Capital Markets",
           "Healthcare Plans", "Financial Conglomerates")
for c in idx["companies"]:
    d = json.loads((SITE / "data" / f"{c['ticker']}.json").read_text())
    ind = d.get("industry")
    # 6099 and 6199 are catch-all codes: each company under them is checked by hand, never assumed.
    catch_all = d.get("sic") in (6099, 6199) and c["ticker"] not in ("AXP", "SOFI", "SYF", "DAVE")
    if d.get("financial") and (catch_all or (ind and c["ticker"] != "DAVE" and not ind.startswith(LENDERS))):  # Dave lends through an app
        flag(c["ticker"], "financial", "check", "debt_hidden", f"Classée société financière (ratios de dette masqués) alors que son secteur est « {ind} »")
prev = {}
if (STATE / "audit.json").exists():
    prev = json.loads((STATE / "audit.json").read_text()).get("seen", {})
listed = {c["ticker"] for c in idx["companies"]}
seen = {k: sorted((set(prev.get(k, [])) & listed) | have_now[k]) for k in FIELDS}
for k, label in FIELDS.items():
    for t in sorted(set(seen[k]) - have_now[k]):
        flag(t, k, "check", "lost_data", f"Donnée disparue depuis une mise à jour précédente : {label}")

out = {"generated": f"{pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC", "companies": len(idx["companies"]),
       "block": sum(f["level"] == "block" for f in flags), "check": sum(f["level"] == "check" for f in flags), "flags": flags}
(SITE / "data" / "audit.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
STATE.mkdir(parents=True, exist_ok=True)
(STATE / "audit.json").write_text(json.dumps({**out, "coverage": per_market, "seen": seen, "listed": sorted(have)}, ensure_ascii=False, indent=1))
by = pd.Series([f["code"] for f in flags]).value_counts() if flags else pd.Series(dtype=int)
print(f"audit: {out['companies']} companies, {out['block']} blocking, {out['check']} to check")
print(by.to_string())
# A field that vanished from many pages at once means a failed collection: stop here, so the run
# neither publishes the pages nor saves the data, and the site stays as it was.
for k, label in FIELDS.items():
    lost = sum(f["code"] == "lost_data" and f["key"] == k for f in flags)
    if lost > 0.05 * len(idx["companies"]):
        sys.exit(f"audit: {label} lost on {lost} pages, not publishing")
