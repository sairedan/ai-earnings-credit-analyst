"""Build the event panel: one row per earnings release, with signals and returns.

What is known when, for each column:
  sue            EPS of the quarter is in the release itself; the scale uses past quarters only.
  lex_*, llm_*   computed from the release text, published at `filed`.
  cr_*           XBRL facts filed strictly before the release day (in practice last quarter).
  car_*, ar_*    returns from day 0, the first session that can react to the release.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

from . import config, credit, prices, sec, xbrl
from .extract import PROMPT_VERSION, Extractor, cached_extraction, company_name_variants, features
from .scoring import LexiconScorer, guidance_status, strip_safe_harbor

log = logging.getLogger(__name__)

PATH_DAYS = range(-5, 21)  # daily abnormal returns kept for the event-study chart


def standardized_surprise(eps: pd.DataFrame, min_history: int = 4) -> pd.Series:
    """SUE: seasonal random-walk surprise scaled by the volatility of past surprises.

    surprise_q = EPS_q - EPS_{q-4};  SUE_q = surprise_q / std(surprise over the 8 prior quarters).
    Only past quarters enter the denominator, so SUE is known at the release.
    """
    e = eps.set_index("end")["eps"]
    diff = e - e.shift(4)
    scale = diff.shift(1).rolling(8, min_periods=min_history).std()
    return (diff / scale.replace(0, np.nan)).rename("sue")


def match_eps_to_release(eps_ends: pd.Series, filed: pd.Series, max_days: int = 70) -> pd.Series:
    """For each release, the latest fiscal quarter that ended 0-70 days before it."""
    out = []
    ends = pd.to_datetime(pd.Series(eps_ends)).sort_values().to_numpy()
    for f in filed:
        f_naive = f.tz_convert("America/New_York").tz_localize(None) if f.tzinfo else f
        cand = ends[(ends <= np.datetime64(f_naive)) & (ends >= np.datetime64(f_naive - pd.Timedelta(days=max_days)))]
        out.append(pd.Timestamp(cand.max()) if len(cand) else pd.NaT)
    return pd.Series(out, index=filed.index)


def one_release_per_quarter(ev: pd.DataFrame) -> pd.DataFrame:
    """Keep the results release of each quarter, drop the other item 2.02 filings.

    Many firms file twice for one quarter: Tesla its deliveries on the 2nd, its results on the
    21st. Both used to carry the quarter's earnings surprise, so the first one held a number not
    yet public. The results release is the one that is both long and filed at the firm's usual
    delay after that quarter's end (year-end results take longer): share of the longest text
    minus one point per 15 days away from the usual date."""
    d = ev.copy()
    q = pd.to_datetime(d["quarter_end"], format="mixed").dt.normalize()
    t = pd.to_datetime(d["filed"], utc=True, format="mixed")
    d["_q"], d["_t"], d["_m"] = q, t, q.dt.month
    d["_lag"] = (t.dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize() - q).dt.days
    d = d[d["_q"].notna()]
    share = d["n_chars"] / d.groupby(["ticker", "_q"])["n_chars"].transform("max")
    alone, longest = d[~d.duplicated(["ticker", "_q"], keep=False)], d[share == 1]
    usual = pd.Series(np.nan, index=d.index)
    for ref, keys in ((alone, ["ticker", "_m"]), (alone, ["ticker"]), (longest, ["ticker", "_m"]), (longest, ["ticker"])):
        med = ref.groupby(keys)["_lag"].median().rename("_u").reset_index()
        usual = usual.fillna(d[keys].merge(med, on=keys, how="left")["_u"].set_axis(d.index))
    d["_score"] = share - (d["_lag"] - usual).abs() / 15
    # Nobody closes a quarter in a week: that is a deliveries or volumes update.
    d["_score"] -= (d["_lag"] < 9).astype(float)
    order = d.sort_values(["_score", "_t"], ascending=[False, True])
    extra = order.index[order.duplicated(["ticker", "_q"])]
    return ev.drop(index=extra).reset_index(drop=True)


def read_universe(path: str) -> list[dict]:
    """CSV with a `ticker` column and optionally `cik`, `start`, `end` (index membership).

    Giving CIKs lets the study include companies that later left the index or were
    delisted, which company_tickers.json no longer lists: that is the survivorship fix.
    """
    u = pd.read_csv(path)
    return u.to_dict("records")


def build_events(universe: list[dict], start: str, end: str, use_llm: bool = False,
                 extractor: Extractor | None = None) -> pd.DataFrame:
    lex = LexiconScorer()
    if use_llm:
        extractor = extractor or Extractor()
    rows = []
    for member in universe:
        t = str(member["ticker"]).upper()
        try:
            cik = int(member["cik"]) if pd.notna(member.get("cik", np.nan)) else sec.ticker_to_cik(t)
            filings = sec.earnings_8k_filings(cik)
            info = sec.company_info(cik)
            store = xbrl.FactStore.load(cik, t)
        except Exception as exc:  # one bad ticker must not stop a 300-ticker run
            log.warning("%s skipped: %s", t, exc)
            continue
        lo = pd.Timestamp(member.get("start") if pd.notna(member.get("start", np.nan)) else start, tz="America/New_York")
        hi = pd.Timestamp(member.get("end") if pd.notna(member.get("end", np.nan)) else end, tz="America/New_York")
        filings = filings[(filings["filed"] >= max(lo, pd.Timestamp(start, tz="America/New_York"))) &
                          (filings["filed"] <= min(hi, pd.Timestamp(end, tz="America/New_York")))]
        eps = xbrl.eps_series(store)
        sue = standardized_surprise(eps) if len(eps) else pd.Series(dtype=float)
        quarter = match_eps_to_release(eps["end"], filings["filed"]) if len(eps) else pd.Series(pd.NaT, index=filings.index)
        names = company_name_variants(info["name"], info["tickers"] or [t])
        prev_guidance: list[dict] = []
        n_before = len(rows)

        def fetch(f):
            try:
                return sec.fetch_release(t, cik, f["accessionNumber"], f["filed"], f["primaryDocument"])
            except Exception as exc:
                log.warning("%s %s: %s", t, f["accessionNumber"], exc)
                return None

        # Downloads run in parallel (network-bound, shared rate limit); scoring stays in order.
        with ThreadPoolExecutor(max_workers=6) as pool:
            fetched = list(pool.map(fetch, [f for _, f in filings.iterrows()]))
        for (idx, f), rel in zip(filings.iterrows(), fetched):
            if rel is None:
                continue
            if len(rel.text) < 1500:  # cover page only, no press release attached
                continue
            q_end = quarter.get(idx)
            row = {"ticker": t, "cik": cik, "sic": info["sic"], "filed": f["filed"],
                   "accession": f["accessionNumber"], "url": rel.url, "quarter_end": q_end,
                   "n_chars": len(rel.text), "sue": sue.get(q_end, np.nan) if pd.notna(q_end) else np.nan}
            row.update({f"lex_{k}": v for k, v in lex.score(rel.text).as_dict().items() if k != "source"})
            if guidance_status(strip_safe_harbor(rel.text)) == "unread":
                row["lex_guidance"] = np.nan  # not readable is not "unchanged": no effect on the score
            row.update(credit.credit_features(store, f["filed"]))
            if use_llm:
                try:
                    ex = cached_extraction(extractor, f["accessionNumber"], release_text=rel.text, names=names,
                                           previous_guidance=prev_guidance)
                    prev_guidance = [g.model_dump() for g in ex.guidance]
                    row.update(features(ex))
                    row["prompt_version"] = PROMPT_VERSION
                except Exception as exc:
                    log.warning("LLM failed on %s: %s", rel.url, exc)
            rows.append(row)
        log.info("%s: %d releases", t, len(rows) - n_before)

    ev = pd.DataFrame(rows)
    if ev.empty:
        return ev
    return add_returns(add_changes(one_release_per_quarter(ev)), start, end)


def add_changes(ev: pd.DataFrame) -> pd.DataFrame:
    """Tone level is sticky (some firms always sound upbeat), so the news is in how this
    release differs from the firm's own past releases:
      d_x = x minus the previous release;  s_x = x minus the mean of all previous releases.
    Both use only earlier releases."""
    # A fresh index: after a concat (daily update) labels repeat and transform() would misalign.
    order = pd.to_datetime(ev["filed"], utc=True, format="mixed")
    ev = ev.assign(_t=order).sort_values(["ticker", "_t"]).drop(columns="_t").reset_index(drop=True)
    for col in [c for c in ("lex_tone", "llm_tone", "lex_uncertainty", "llm_uncertainty") if c in ev.columns]:
        g = ev.groupby("ticker")[col]
        ev[f"d_{col}"] = g.diff()
        past_mean = g.transform(lambda x: x.shift(1).expanding(min_periods=2).mean())
        ev[f"s_{col}"] = ev[col] - past_mean
    return ev


def add_returns(ev: pd.DataFrame, start: str, end: str) -> pd.DataFrame:
    pad_end = (pd.Timestamp(end) + pd.Timedelta(days=60)).strftime("%Y-%m-%d")
    bench = {t: prices.benchmark_for(s, t) for t, s in ev.groupby("ticker")["sic"].first().items()}
    closes = prices.load_prices(ev["ticker"].unique().tolist() + list(set(bench.values())), start, pad_end)
    cal = closes.index
    out = {k: [] for k in ["day0", "benchmark", "car_reaction", "car_drift", "car_reaction_mkt", "car_drift_mkt"]}
    paths = {k: [] for k in PATH_DAYS}
    cache: dict[tuple, pd.Series] = {}
    for _, r in ev.iterrows():
        t = r["ticker"]
        d0 = prices.event_day0(r["filed"], cal) if t in closes else None
        out["day0"].append(cal[d0] if d0 is not None else pd.NaT)
        b = bench[t] if bench[t] in closes else config.MARKET_TICKER
        out["benchmark"].append(b)
        for suffix, ref in (("", b), ("_mkt", config.MARKET_TICKER)):
            if d0 is None:
                out[f"car_reaction{suffix}"].append(np.nan); out[f"car_drift{suffix}"].append(np.nan)
                continue
            ar = cache.setdefault((t, ref), prices.abnormal_returns(closes, t, ref))
            out[f"car_reaction{suffix}"].append(prices.window_car(ar, d0, config.REACTION_WINDOW))
            out[f"car_drift{suffix}"].append(prices.window_car(ar, d0, config.DRIFT_WINDOW))
        ar = cache.get((t, b))
        for k in PATH_DAYS:
            paths[k].append(float(ar.iloc[d0 + k]) if d0 is not None and 0 <= d0 + k < len(ar) else np.nan)
    for k, v in out.items():
        ev[k] = v
    for k, v in paths.items():
        ev[f"ar_{k}"] = v
    return ev
