"""Settings shared by every module. Override with environment variables."""
from __future__ import annotations

import os
from pathlib import Path

# The repository root. A regular (non editable) install puts this file in site-packages, so fall back
# to the working directory: without it universe/splits.csv was silently not found on GitHub.
ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / "universe").is_dir():
    ROOT = Path.cwd()
CACHE_DIR = Path(os.environ.get("EA_CACHE_DIR", ROOT / "data" / "cache"))
RESULTS_DIR = Path(os.environ.get("EA_RESULTS_DIR", ROOT / "results"))

# The SEC asks every automated client to identify itself with a name and an email.
# Set EA_SEC_USER_AGENT="Prenom Nom prenom@exemple.com" before running.
SEC_USER_AGENT = os.environ.get("EA_SEC_USER_AGENT", "")
SEC_MAX_REQ_PER_SEC = 8  # SEC fair-access limit is 10/s

MARKET_TICKER = "SPY"  # market benchmark
# "sector": car_reaction / car_drift are net of the company's sector ETF (XLK, XLF...);
# car_*_mkt are always net of SPY, so both are reported.
BENCHMARK = os.environ.get("EA_BENCHMARK", "sector")

# Event windows, in trading days relative to day 0 (first session that can react).
REACTION_WINDOW = (0, 1)   # explanatory: does the score line up with the move?
DRIFT_WINDOW = (2, 20)     # tradable: enter at close of day +1, hold 19 sessions

# Round-trip trading cost per leg, in basis points, for the long-short backtest.
COST_BPS = float(os.environ.get("EA_COST_BPS", 10))

LLM_MODEL = os.environ.get("EA_LLM_MODEL", "claude-opus-5-5")


def yahoo_symbol(ticker: str) -> str:
    """US share classes are written BRK.B in index lists and BRK-B by Yahoo and the SEC.
    Exchange suffixes (.PA, .T, .KS...) never are .A or .B, so only those two are converted."""
    import re
    return re.sub(r"^([A-Z]+)\.([AB])$", r"\1-\2", ticker)
