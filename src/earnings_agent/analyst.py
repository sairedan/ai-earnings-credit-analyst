"""One company, one quarter: collect, extract, verify, compute credit ratios.

`analyse("MSFT")` returns a Report that note.py turns into the one-page note.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache

import pandas as pd

from . import credit, forecasts, sec, verify
from .dataset import match_eps_to_release
from .extract import PROMPT_VERSION, Extraction, Extractor, cached_extraction, company_name_variants
from .scoring import LexiconScorer, Score, guidance_evidence, guidance_status, guidance_rule, strip_safe_harbor
from .xbrl import FactStore

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _lexicon() -> LexiconScorer:
    """Loading the word lists takes a second: once per run, not per company."""
    return LexiconScorer()


@dataclass
class Report:
    ticker: str
    company: str
    cik: int
    sic_description: str
    filed: pd.Timestamp
    quarter_end: pd.Timestamp | None
    release_url: str
    periodic_url: str | None
    extraction: Extraction | None
    checks: list[verify.Check]
    credit: credit.CreditMetrics | None
    lexicon: Score
    prompt_version: str = PROMPT_VERSION
    model: str = ""
    warnings: list[str] = field(default_factory=list)
    # Without the LLM: the quarter's headline figures straight from XBRL, and the rule-based guidance signal.
    xbrl_figures: list[dict] = field(default_factory=list)
    guidance_rule: int | None = None
    guidance_status: str = ""   # change, kept, unread or none (scoring.guidance_status)
    credit_status: str = ""   # ok, no_debt, financial (ratios do not apply) or incomplete
    guidance_evidence: list[dict] = field(default_factory=list)
    credit_late: bool = False   # the ratios use an earlier quarter until the latest debt is known
    forecasts: list[dict] = field(default_factory=list)   # ranges read as numbers (forecasts.py)


def releases(ticker: str) -> tuple[int, pd.DataFrame]:
    cik = sec.ticker_to_cik(ticker)
    return cik, sec.earnings_8k_filings(cik)


def analyse(ticker: str, accession: str | None = None, use_llm: bool = True,
            extractor: Extractor | None = None, previous_guidance: bool = True,
            outside_debt: dict | None = None, outside_income: dict | None = None, lender: bool = False) -> Report:
    """`outside_debt`: Yahoo's debt by quarter, to check the XBRL figure. `outside_income`: its
    last twelve months, for lines missing from XBRL. `lender`: a mortgage trust or a lending fund,
    which SIC codes do not tell from a landlord or an ordinary company: debt ratios do not apply."""
    cik, filings = releases(ticker)
    if filings.empty:
        raise ValueError(f"No earnings 8-K (item 2.02) found for {ticker}")
    info = sec.company_info(cik)
    store = FactStore.load(cik, ticker.upper())
    i = filings.index[filings["accessionNumber"] == accession][0] if accession else filings.index[-1]
    f = filings.loc[i]
    rel = sec.fetch_release(ticker, cik, f["accessionNumber"], f["filed"], f["primaryDocument"])
    ends = pd.Series(store.quarter_ends())
    q_end = match_eps_to_release(ends, pd.Series([f["filed"]])).iloc[0] if len(ends) else None
    q_end = None if q_end is None or pd.isna(q_end) else pd.Timestamp(q_end)

    warnings: list[str] = []
    periodic, liquidity = None, ""
    if q_end is not None:
        try:
            periodic = sec.periodic_report(cik, q_end)
            liquidity = sec.liquidity_section(periodic["text"]) if periodic else ""
        except Exception as exc:  # the note still works from the release alone
            warnings.append(f"10-Q/10-K not read: {exc}")
    if periodic is None:
        warnings.append("No XBRL figures for this quarter in the SEC database yet: figures are checked against them once there are.")

    ex, model = None, ""
    names = company_name_variants(info["name"], info["tickers"] or [ticker])
    if use_llm:
        extractor = extractor or Extractor()
        model = extractor.model
        prev_guidance = []
        if previous_guidance and i != filings.index[0]:
            p = filings.loc[filings.index[filings.index.get_loc(i) - 1]]
            try:
                prel = sec.fetch_release(ticker, cik, p["accessionNumber"], p["filed"], p["primaryDocument"])
                pex = cached_extraction(extractor, p["accessionNumber"], release_text=prel.text, names=names)
                prev_guidance = [g.model_dump() for g in pex.guidance]
            except Exception as exc:
                warnings.append(f"Previous guidance not available: {exc}")
        ex = cached_extraction(extractor, f["accessionNumber"], release_text=rel.text, names=names,
                               previous_guidance=prev_guidance, liquidity_text=liquidity)

    source_text = rel.text + " " + liquidity
    checks = verify.verify(ex, source_text, store, q_end, names=names) if ex else []

    cm, credit_late = None, False
    financial = lender or credit.is_financial(info.get("sic"), ticker.upper())
    # The 10-Q often comes weeks after the release: until then the ratios use the last filed quarter.
    until = q_end if q_end is not None else pd.Timestamp(f["filed"]).tz_localize(None)
    avail = [e for e in store.quarter_ends() if e <= until + pd.Timedelta(days=7)]
    if avail and (until - avail[-1]).days < 250 and not financial:
        cm = credit.metrics(store, avail[-1], outside=outside_debt, income=outside_income)
        # The latest quarter's debt or EBITDA cannot be told yet (Yahoo is a few weeks behind): the one before.
        no_debt = cm.debt_basis == "none"
        if not no_debt and (cm.debt is None or cm.ebitda_ttm is None) and len(avail) > 1 and (avail[-1] - avail[-2]).days < 110:
            older = credit.metrics(store, avail[-2], outside=outside_debt, income=outside_income)
            if older.debt_basis == "none" or (older.debt is not None and (cm.debt is None or older.ebitda_ttm is not None)):
                cm, credit_late = older, True
        if q_end is None or abs((cm.period_end - q_end).days) > 7:
            warnings.append(f"Credit ratios use an earlier quarter ({cm.period_end:%Y-%m-%d}).")

    if cm is None and not financial and not avail:
        cm = credit.from_yahoo(outside_debt, outside_income)

    credit_status = ("financial" if financial else
                     "no_debt" if cm is not None and cm.debt_basis == "none" else
                     "ok" if cm is not None and cm.leverage is not None and cm.coverage is not None else "incomplete")

    xbrl_figures: list[dict] = []
    if ex is None and q_end is not None:
        labels = {"revenue": "Revenue", "operating_income": "Operating income", "net_income": "Net income",
                  "eps_diluted": "Diluted EPS", "operating_cash_flow": "Operating cash flow"}
        for name, label in labels.items():
            cur = store.quarter(name, q_end)
            if cur is None:
                continue
            prev = store.quarter(name, q_end - pd.DateOffset(years=1))
            yoy = (cur.value / prev.value - 1) if prev is not None and prev.value > 0 and cur.value > 0 else None
            xbrl_figures.append({"metric": name, "label": label, "value": cur.value,
                                 "prior_year": prev.value if prev is not None else None, "yoy": yoy,
                                 "url": cur.source_url(cik)})
            if name == "eps_diluted":
                xbrl_figures[-1]["ties"] = bool(store.eps_ties(q_end) and store.eps_ties(q_end - pd.DateOffset(years=1)))

    numbers: list[dict] = []
    if ex is None:
        revenue = next((x["value"] for x in xbrl_figures if x["metric"] == "revenue"), None)
        now, before = forecasts.read(strip_safe_harbor(rel.text), revenue), {}
        at = filings.index.get_loc(i)
        if now and at > 0:
            p = filings.iloc[at - 1]
            try:
                prel = sec.fetch_release(ticker, cik, p["accessionNumber"], p["filed"], p["primaryDocument"])
                before = forecasts.read(strip_safe_harbor(prel.text), revenue)
            except Exception as exc:  # the ranges are shown without a comparison
                log.warning("%s: previous release not read: %s", ticker, exc)
        numbers = forecasts.compare(now, before)

    return Report(ticker=ticker.upper(), company=info["name"], cik=cik, sic_description=info["sic_description"],
                  filed=f["filed"], quarter_end=q_end, release_url=rel.url,
                  periodic_url=periodic["url"] if periodic else None, extraction=ex, checks=checks,
                  credit=cm, lexicon=_lexicon().score(rel.text), model=model, warnings=warnings,
                  xbrl_figures=xbrl_figures, forecasts=numbers, credit_late=credit_late, credit_status=credit_status, guidance_rule=None if ex else guidance_rule(strip_safe_harbor(rel.text)),
                  guidance_evidence=guidance_evidence(strip_safe_harbor(rel.text)),
                  guidance_status=guidance_status(strip_safe_harbor(rel.text)))


def to_json(r: Report) -> str:
    return json.dumps({
        "ticker": r.ticker, "company": r.company, "filed": str(r.filed), "quarter_end": str(r.quarter_end),
        "release_url": r.release_url, "prompt_version": r.prompt_version, "model": r.model,
        "extraction": r.extraction.model_dump() if r.extraction else None,
        "checks": [c.as_dict() for c in r.checks],
        "credit": {k: (str(v) if isinstance(v, pd.Timestamp) else v) for k, v in r.credit.as_dict().items()} if r.credit else None,
        "credit_alerts": r.credit.alerts if r.credit else [],
        "verification": verify.summary(r.checks), "warnings": r.warnings,
    }, indent=1, default=str)
