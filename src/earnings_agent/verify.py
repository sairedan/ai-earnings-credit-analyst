"""Check every LLM item against the source text and every figure against XBRL.

Two independent checks:
  1. Quote check: the quote must be in the document (after normalising spaces, quotes and
     dashes). An item whose quote cannot be found is marked `quote_not_found` and is never
     shown as a fact in the note.
  2. Number check: the figure must match the XBRL value for the same concept and period
     within a tolerance. Non-GAAP figures have no XBRL counterpart and are marked as such.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass

import pandas as pd

from .extract import Extraction, Figure, anonymise
from .xbrl import FactStore

REL_TOL = 0.005   # 0.5%: covers rounding to "$1.23 billion"
EPS_ABS_TOL = 0.011

# metric -> (xbrl name, how the period maps)
XBRL_MAP = {
    "revenue": "revenue", "net_income": "net_income", "eps_diluted": "eps_diluted",
    "operating_income": "operating_income", "interest_expense": "interest_expense",
    "operating_cash_flow": "operating_cash_flow", "cash": "cash",
}


def _norm(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[\u2018\u2019\u201a\u201b`´]", "'", s)
    s = re.sub(r"[\u201c\u201d\u201e\u201f]", '"', s)
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)
    s = s.replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


def quote_found(quote: str, text: str, shingle: int = 6, min_share: float = 0.85) -> bool:
    """Exact match after normalisation, or (for quotes spanning table cells the HTML
    flattening split differently) at least 85% of 6-word windows found in order-free form."""
    q, t = _norm(quote), _norm(text)
    if not q:
        return False
    if q in t:
        return True
    words = q.split()
    if len(words) < shingle:
        return False
    grams = [" ".join(words[i:i + shingle]) for i in range(len(words) - shingle + 1)]
    return sum(g in t for g in grams) / len(grams) >= min_share


def stated_precision(fig: Figure) -> float | None:
    """How precisely the quote states the figure, in the figure's units: "$3.3 billion" is
    only known to +/- $0.05 billion. None if the number is not in its own quote."""
    v = abs(fig.value)
    for raw in re.findall(r"\d[\d,]*\.?\d*", fig.quote):
        raw = raw.rstrip(".,")
        n = float(raw.replace(",", ""))
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        for scale in (1, 1e3, 1e6, 1e9):
            if v and abs(n * scale - v) / v < 0.006:
                return 0.5 * 10 ** -decimals * scale
    return None


def number_in_quote(fig: Figure) -> bool:
    """The number must appear in its own quote in some written form (1,234.5 / 1.23 billion)."""
    return stated_precision(fig) is not None


@dataclass
class Check:
    kind: str          # figure / guidance / credit / red_flag / tone
    label: str
    value: float | None
    xbrl_value: float | None
    status: str        # verified / mismatch / not_in_xbrl / non_gaap / quote_not_found / quote_ok
    quote: str
    xbrl_concept: str = ""
    xbrl_url: str = ""
    note: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def _close(a: float, b: float, metric: str, rounding: float = 0.0) -> bool:
    """Equal within 0.5% (EPS: $0.01), or within the rounding of the stated number,
    so "$3.3 billion" matches a filed 3,274 million."""
    if metric == "eps_diluted":
        return abs(a - b) <= max(EPS_ABS_TOL, rounding + 1e-9)
    return abs(a - b) <= max(REL_TOL * max(abs(b), 1.0), rounding * 1.0001)


def check_figure(fig: Figure, text: str, store: FactStore | None, period_end) -> Check:
    c = Check("figure", fig.label, fig.value, None, "", fig.quote)
    if not quote_found(fig.quote, text):
        c.status = "quote_not_found"
        return c
    if not number_in_quote(fig):
        c.status, c.note = "quote_not_found", "the number is not in its quote"
        return c
    if fig.basis == "non_gaap":
        c.status, c.note = "non_gaap", "company-defined measure, no XBRL equivalent"
        return c
    name = XBRL_MAP.get(fig.metric)
    if store is None or name is None or period_end is None or pd.isna(period_end):
        c.status = "not_in_xbrl"
        return c
    end = pd.Timestamp(period_end)
    if fig.period == "prior_year_quarter":
        end = end - pd.DateOffset(years=1)
    if fig.period == "current_year_to_date":
        c.status, c.note = "not_in_xbrl", "year-to-date figures are not checked"
        return c
    fact = store.get(name, end)
    if fact is None:
        c.status, c.note = "not_in_xbrl", "no XBRL fact yet (the 10-Q may not be filed)"
        return c
    c.xbrl_value, c.xbrl_concept, c.xbrl_url = fact.value, fact.concept, fact.source_url(store.cik)
    if fact.derived:
        c.note = f"XBRL quarter derived: {fact.derived}"
    c.status = "verified" if _close(fig.value, fact.value, fig.metric, stated_precision(fig) or 0.0) else "mismatch"
    return c


def verify(ex: Extraction, text: str, store: FactStore | None, period_end,
           names: list[str] | None = None) -> list[Check]:
    """`names`: the strings masked before the text went to the model. Quotes come back with
    'the Company' in place of the name, so they are searched in the masked text too."""
    if names:
        text = text + "\n" + anonymise(text, names)
    checks = [check_figure(f, text, store, period_end) for f in ex.figures]
    for g in ex.guidance:
        checks.append(Check("guidance", f"{g.metric} {g.period}: {g.direction}", g.high or g.low, None,
                            "quote_ok" if quote_found(g.quote, text) else "quote_not_found", g.quote))
    for cs in ex.credit:
        checks.append(Check("credit", f"{cs.topic} ({cs.assessment})", None, None,
                            "quote_ok" if quote_found(cs.quote, text) else "quote_not_found", cs.quote))
    for rf in ex.red_flags:
        checks.append(Check("red_flag", rf.summary, None, None,
                            "quote_ok" if quote_found(rf.quote, text) else "quote_not_found", rf.quote))
    checks.append(Check("tone", f"tone {ex.tone:+.2f}", ex.tone, None,
                        "quote_ok" if quote_found(ex.tone_quote, text) else "quote_not_found", ex.tone_quote))
    return checks


def summary(checks: list[Check]) -> dict:
    figs = [c for c in checks if c.kind == "figure"]
    comparable = [c for c in figs if c.status in ("verified", "mismatch")]
    quotes = [c for c in checks if c.status != "" ]
    return {
        "figures": len(figs),
        "figures_checked_vs_xbrl": len(comparable),
        "figures_verified": sum(c.status == "verified" for c in comparable),
        "figures_mismatch": sum(c.status == "mismatch" for c in comparable),
        "items_quote_not_found": sum(c.status == "quote_not_found" for c in quotes),
        "items": len(quotes),
    }
