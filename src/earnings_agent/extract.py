"""LLM extraction: Claude reads a release and returns figures, guidance, tone and credit
signals as validated JSON, each item with the sentence it came from.

Rules that make the output checkable:
  * Every item carries a verbatim quote. verify.py rejects items whose quote is not in the text.
  * Figures are returned as plain numbers in dollars (or dollars per share), with GAAP or
    non-GAAP stated, so they can be compared to XBRL.
  * The prompt is frozen: PROMPT_VERSION is a hash of the instructions and the schema and
    is stored with every extraction. Changing the prompt after looking at test results
    would be fitting on the test set; the hash makes that visible.
  * Company name and ticker are masked before the text is sent, and the model is told not
    to use outside knowledge. That limits, but does not remove, look-ahead from training
    data: see the README and `test --after`.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from . import config

Metric = Literal["revenue", "net_income", "eps_diluted", "operating_income", "operating_cash_flow",
                 "cash", "total_debt", "interest_expense", "other"]


class Figure(BaseModel):
    metric: Metric
    label: str = Field(description="The line item as the company names it")
    period: Literal["current_quarter", "prior_year_quarter", "current_year_to_date", "period_end_balance"]
    value: float = Field(description="Number in US dollars (or dollars per share for EPS), e.g. 1.2 billion -> 1200000000")
    basis: Literal["gaap", "non_gaap"]
    quote: str = Field(description="Verbatim sentence or table row containing the number")


class Guidance(BaseModel):
    metric: Literal["revenue", "eps", "margin", "operating_income", "cash_flow", "capex", "other"]
    period: str = Field(description="Period the guidance covers, as stated, e.g. 'fiscal 2025' or 'Q3'")
    direction: Literal["raised", "lowered", "maintained", "initiated", "withdrawn", "unclear"]
    low: Optional[float] = None
    high: Optional[float] = None
    previous_low: Optional[float] = None
    previous_high: Optional[float] = None
    quote: str


class CreditSignal(BaseModel):
    topic: Literal["debt_issuance", "debt_repayment", "maturities", "covenants", "liquidity",
                   "credit_rating", "refinancing", "shareholder_returns", "impairment", "other"]
    assessment: Literal["positive", "neutral", "negative"]
    summary: str = Field(description="One sentence, analyst style")
    quote: str


class RedFlag(BaseModel):
    summary: str
    quote: str


class Extraction(BaseModel):
    summary: str = Field(description="Two sentences an analyst would put at the top of a note")
    figures: list[Figure]
    guidance: list[Guidance]
    credit: list[CreditSignal]
    red_flags: list[RedFlag]
    tone: float = Field(description="Management tone from -1 very negative to +1 very positive")
    tone_quote: str = Field(description="Verbatim sentence that best shows the tone")
    uncertainty: float = Field(description="0 confident and specific to 1 hedged and vague")
    text_surprise: float = Field(description="-1 the text reads as a clear miss, +1 as a clear beat, 0 in line or unclear")


SYSTEM = """You are a sell-side equity and credit analyst. You read one quarterly earnings press \
release (and possibly the liquidity section of the 10-Q) and fill the schema.

Rules:
- Use only the text given. Do not use anything you know about the company, its industry or how \
its stock moved. The company name is masked on purpose.
- Every quote must be copied verbatim from the text, short (one sentence or one table row), and \
must contain the number or statement it supports. If you cannot quote it, leave the item out.
- Figures: report the headline GAAP figures for the current quarter (revenue, net income, diluted \
EPS, operating income) and period-end cash and total debt when stated. Add the non-GAAP figure the \
company highlights, marked non_gaap. Convert to plain dollars: "$1.2 billion" -> 1200000000; \
EPS stays in dollars per share. Use the prior-year quarter only when it is explicitly shown.
- Guidance: one item per metric and period. Compare to the previous guidance if the release or the \
PREVIOUS GUIDANCE block states it; otherwise use maintained/initiated only when the text says so, \
and unclear when it does not.
- Credit: debt raised or repaid, maturities, covenants, liquidity, rating actions, refinancing, \
buybacks and dividends that change leverage.
- Ignore the forward-looking statements safe-harbor boilerplate when judging tone."""

PROMPT_VERSION = hashlib.sha256(
    (SYSTEM + json.dumps(Extraction.model_json_schema(), sort_keys=True)).encode()
).hexdigest()[:12]

DIRECTION_SCORE = {"raised": 1, "initiated": 0, "maintained": 0, "unclear": 0, "lowered": -1, "withdrawn": -1}


def anonymise(text: str, names: list[str]) -> str:
    for n in sorted({n for n in names if n and len(n) > 1}, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(n)}\b", "the Company", text, flags=re.I)
    return text


def company_name_variants(name: str, tickers: list[str]) -> list[str]:
    """'APPLE INC.' -> ['APPLE INC.', 'APPLE INC', 'Apple', ...] plus tickers."""
    base = re.sub(r"[,.]", "", name).strip()
    short = re.sub(r"\b(inc|corp|corporation|co|company|ltd|plc|holdings?|group|the)\b", "", base, flags=re.I).strip()
    return [name, base, short, *tickers]


class Extractor:
    max_chars = 150_000  # ~40k tokens; a release with tables is usually 10-60k characters

    def __init__(self, model: str | None = None, client=None) -> None:
        if client is None:
            import anthropic

            client = anthropic.Anthropic()
        self._client = client
        self.model = model or config.LLM_MODEL

    def extract(self, release_text: str, names: list[str] | None = None,
                previous_guidance: list[dict] | None = None, liquidity_text: str = "") -> Extraction:
        body = release_text + (f"\n\n<liquidity_section_10q>\n{liquidity_text}\n</liquidity_section_10q>" if liquidity_text else "")
        if len(body) > self.max_chars:
            raise ValueError(f"Document is {len(body):,} characters, above the {self.max_chars:,} cap; "
                             "split it rather than truncate it")
        body = anonymise(body, names or [])
        prev = anonymise(json.dumps(previous_guidance or [], indent=1), names or [])
        resp = self._client.beta.messages.parse(
            model=self.model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "medium"},
            system=SYSTEM,
            messages=[{"role": "user", "content":
                       f"<previous_guidance>\n{prev}\n</previous_guidance>\n\n<release>\n{body}\n</release>"}],
            output_format=Extraction,
        )
        if resp.stop_reason == "refusal" or resp.parsed_output is None:
            raise RuntimeError(f"No extraction (stop_reason={resp.stop_reason})")
        return resp.parsed_output


def guidance_score(ex: Extraction) -> float:
    """Average direction over the guidance items: +1 all raised, -1 all lowered/withdrawn."""
    items = [DIRECTION_SCORE[g.direction] for g in ex.guidance]
    return float(sum(items) / len(items)) if items else 0.0


def features(ex: Extraction) -> dict:
    """The numbers the event study uses."""
    return {
        "llm_tone": max(-1.0, min(1.0, ex.tone)),
        "llm_uncertainty": max(0.0, min(1.0, ex.uncertainty)),
        "llm_text_surprise": max(-1.0, min(1.0, ex.text_surprise)),
        "llm_guidance": guidance_score(ex),
        "llm_guidance_n": len(ex.guidance),
        "llm_credit_net": sum({"positive": 1, "neutral": 0, "negative": -1}[c.assessment] for c in ex.credit),
        "llm_red_flags": len(ex.red_flags),
    }


def cached_extraction(extractor: Extractor, accession: str, **kwargs) -> Extraction:
    """Extractions are cached per filing, prompt version and model, so a rerun costs nothing
    and a prompt change can never silently mix with old results."""
    path = config.CACHE_DIR / "extractions" / f"{accession}_{PROMPT_VERSION}_{extractor.model}.json"
    if path.exists():
        return Extraction.model_validate_json(path.read_text())
    ex = extractor.extract(**kwargs)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(ex.model_dump_json(indent=1))
    return ex
