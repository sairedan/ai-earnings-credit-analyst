"""Command line entry point.

  earnings-agent note   MSFT                       one-page note for the latest release
  earnings-agent build  --tickers AAPL MSFT ... [--llm]   event panel (or --universe file.csv)
  earnings-agent test   [--after 2026-01-01]        in-sample + out-of-sample event study
  earnings-agent audit  sample|score                error rate vs hand checks
  earnings-agent demo   --synthetic                 whole study offline, planted effects
"""
from __future__ import annotations

import argparse
import logging
from pathlib import Path

import pandas as pd

from . import config, evaluate, report

SP100_SAMPLE = [
    "AAPL", "MSFT", "AMZN", "GOOGL", "META", "NVDA", "JPM", "JNJ", "PG", "XOM", "CVX", "KO", "PEP",
    "WMT", "HD", "MRK", "PFE", "ABBV", "CSCO", "ORCL", "INTC", "IBM", "QCOM", "TXN", "ADBE", "CRM",
    "NKE", "MCD", "SBUX", "DIS", "CMCSA", "VZ", "T", "BA", "CAT", "DE", "HON", "GE", "MMM", "UPS",
    "LMT", "RTX", "GS", "MS", "BAC", "C", "WFC", "AXP", "BLK", "UNH", "CVS", "LLY", "BMY", "AMGN",
    "GILD", "MDT", "TMO", "ABT", "COST", "TGT", "LOW", "BKNG", "NFLX", "PYPL", "AMD", "AVGO", "MU",
    "F", "GM", "COP", "SLB", "DUK", "SO", "NEE", "MO", "PM", "CL", "KHC", "MDLZ", "EMR",
]


def _print(res: pd.DataFrame, title: str) -> None:
    print(f"\n=== {title} ===")
    with pd.option_context("display.width", 200, "display.max_columns", 20, "display.float_format", "{:.3f}".format):
        print(res)


def cmd_build(a) -> None:
    from .dataset import build_events

    from .dataset import read_universe

    universe = read_universe(a.universe) if a.universe else [{"ticker": t} for t in (a.tickers or SP100_SAMPLE)]
    ev = build_events(universe, a.start, a.end, use_llm=a.llm)
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    ev.to_csv(out, index=False)
    print(f"{len(ev)} events from {ev['ticker'].nunique() if len(ev) else 0} tickers -> {out}")


def _load(path: str) -> pd.DataFrame:
    ev = pd.read_csv(path)
    ev["filed"] = pd.to_datetime(ev["filed"], utc=True).dt.tz_convert("America/New_York")
    ev["day0"] = pd.to_datetime(ev["day0"], format="mixed").dt.normalize()
    return ev


TARGETS = {
    "car_reaction": "days 0 to +1 (immediate reaction; long-short shown for information, not tradable)",
    "car_drift": "days +2 to +20 (tradable: enter at the close of day +1)",
}


def cmd_test(a, ev: pd.DataFrame | None = None) -> None:
    ev = _load(a.events) if ev is None else ev
    out_dir = Path(a.results)
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"{len(ev)} events, {ev['ticker'].nunique()} companies, "
          f"{pd.to_datetime(ev['day0']).min():%Y-%m} to {pd.to_datetime(ev['day0']).max():%Y-%m}; "
          f"{ev['car_reaction'].isna().sum()} without prices (dropped)")
    all_feats = ["sue", *evaluate.LEX, *evaluate.CREDIT, *evaluate.LLM]
    for target, label in TARGETS.items():
        tab = evaluate.explain(ev, target, all_feats)
        _print(tab, f"In sample, {target}: {label}  R2 {tab.attrs['r2_%']:.2f}%  n={tab.attrs['n']}  (2-way clustered t)")
        tab.round(4).to_csv(out_dir / f"explain_{target}.csv")
        res, oos = evaluate.run(ev, target, after=a.after, n_perm=a.perm, refit=a.refit)
        if res.empty:
            print(f"{target}: not enough events for a walk-forward test"); continue
        _print(res, f"Out of sample, {target}: {label}, cost {config.COST_BPS:.0f} bps/leg")
        paths = report.write(res, oos, out_dir, target, config.COST_BPS)
        print("written:", ", ".join(str(p) for p in paths))
    p = report.event_study_chart(ev, out_dir)
    if p:
        print("written:", p)


def cmd_demo(a) -> None:
    if a.synthetic:
        from .synthetic import make_events

        print("SYNTHETIC DATA (planted effects, not a market result): news moves the reaction 0.4%/s.d. and the drift 0.15%/s.d.")
        ev = make_events()
    else:
        ev = _load(a.events)
    a.after = None
    cmd_test(a, ev)


def cmd_note(a) -> None:
    from . import analyst, note, verify

    r = analyst.analyse(a.ticker, a.accession, use_llm=not a.no_llm)
    path = note.write(r, Path(a.results))
    (Path(a.results) / f"{path.stem}.json").write_text(analyst.to_json(r))
    s = verify.summary(r.checks)
    print(f"{r.company} ({r.ticker}), release {r.filed:%Y-%m-%d}: "
          f"{s['figures_verified']}/{s['figures_checked_vs_xbrl']} figures match XBRL, "
          f"{s['items_quote_not_found']} item(s) rejected. Note -> {path}")


def cmd_audit(a) -> None:
    from . import audit

    if a.action == "sample":
        p = audit.sample(a.tickers or SP100_SAMPLE[:20], a.n, Path(a.file))
        print(f"Written {p}. Fill the human_ok column with 1 (correct) or 0 (wrong), then run: audit score")
    else:
        audit.print_score(Path(a.file))


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    p = argparse.ArgumentParser(prog="earnings-agent")
    sub = p.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="download releases, score them, compute returns")
    b.add_argument("--tickers", nargs="*")
    b.add_argument("--universe", help="CSV with ticker[,cik,start,end]; includes delisted firms if CIKs are given")
    b.add_argument("--start", default="2012-01-01")
    b.add_argument("--end", default="2025-12-31")
    b.add_argument("--llm", action="store_true", help="also score with Claude (needs credentials)")
    b.add_argument("--out", default=str(config.ROOT / "data" / "events.csv"))
    b.set_defaults(func=cmd_build)

    n = sub.add_parser("note", help="one-page analyst note for one release")
    n.add_argument("ticker")
    n.add_argument("--accession", help="8-K accession number; default: latest release")
    n.add_argument("--no-llm", action="store_true")
    n.add_argument("--results", default=str(config.RESULTS_DIR))
    n.set_defaults(func=cmd_note)

    au = sub.add_parser("audit", help="measure the extractor's error rate")
    au.add_argument("action", choices=["sample", "score"])
    au.add_argument("--tickers", nargs="*")
    au.add_argument("--n", type=int, default=50, help="releases to sample")
    au.add_argument("--file", default=str(config.ROOT / "data" / "audit.csv"))
    au.set_defaults(func=cmd_audit)

    for name, fn in (("test", cmd_test), ("demo", cmd_demo)):
        t = sub.add_parser(name)
        t.add_argument("--events", default=str(config.ROOT / "data" / "events.csv"))
        t.add_argument("--results", default=str(config.RESULTS_DIR))
        t.add_argument("--perm", type=int, default=1000, help="permutations for the p-value")
        t.add_argument("--refit", choices=["Y", "Q"], default="Y", help="walk-forward refit every year or quarter")
        if name == "test":
            t.add_argument("--after", help="only score test quarters from this date (LLM cutoff)")
        else:
            t.add_argument("--synthetic", action="store_true")
        t.set_defaults(func=fn)

    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
