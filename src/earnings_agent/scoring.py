"""Dictionary scorer: Loughran-McDonald finance word lists + rules for guidance.

Free, deterministic and with no look-ahead risk, so it is the baseline every LLM claim is
tested against. The LLM extractor lives in extract.py.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass


_RAISE = re.compile(r"\b(rais(?:es|ed|ing)|increas(?:es|ed|ing)|lift(?:s|ed)|boost(?:s|ed))\b[^.]{0,80}?\b(guidance|outlook|forecast)", re.I)
_RAISE2 = re.compile(r"\b(guidance|outlook|forecast)\b[^.]{0,40}?\b(rais|increas)", re.I)
_LOWER = re.compile(r"\b(lower(?:s|ed|ing)?|reduc(?:es|ed|ing)|cut(?:s|ting)?|narrow(?:s|ed)? (?:the )?(?:top|upper) end)\b[^.]{0,80}?\b(guidance|outlook|forecast)", re.I)
_LOWER2 = re.compile(r"\b(guidance|outlook|forecast)\b[^.]{0,40}?\b(lower|reduc|cut)", re.I)
_WITHDRAW = re.compile(r"\b(withdr[ae]w|suspend(?:s|ed)?)\b[^.]{0,60}?\b(guidance|outlook)", re.I)


@dataclass
class Score:
    tone: float        # -1 (very negative) .. +1 (very positive)
    guidance: int      # -1 lowered/withdrawn, 0 none/maintained, +1 raised
    uncertainty: float # share of uncertainty words, or LLM's 0..1 rating
    source: str

    def as_dict(self) -> dict:
        return asdict(self)


# A comparison with the guidance is not a change of the guidance: "a reduced currency tailwind
# relative to prior guidance", "costs lower than forecasted". Such matches are ignored.
_REFERENCE = re.compile(r"\b(relative to|compared (?:to|with)|versus|vs\.?|than|notwithstanding|from (?:its|our|the) (?:prior|previous))\b", re.I)


# Matches that look like a change of guidance but are not one.
_NOT_A_CHANGE = {
    # "toward the lower end of the range", "raising the lower end": a position, not a cut.
    "lower": re.compile(
        r"\blower[- ](?:end|half)\b"
        # A lower cost or capital budget is not a lower forecast of results.
        r"|\b(?:lower(?:ed|ing|s)?|reduc\w+|cut\w*)\b[\w\s,'-]{0,40}?\b(?:expenses?|costs?|capital|capex|tax rate|interest|debt|leverage|share count|charges?)\b"
        r"|\b(?:capital|capex|expense|cost|tax rate|cash flow forecast)\b[\w\s,'-]{0,25}?\b(?:outlook|forecast|guidance)", re.I),
    # "the forecast represents a projected increase versus 2025" is growth, not a raise.
    "raise": re.compile(
        r"\b(?:ability to forecast|represents?|projected increase|expected increase|an increase of)\b", re.I),
}
# Boilerplate: "we may update or withdraw our outlook at any time".
_HYPOTHETICAL = re.compile(r"\b(may|might|could|would|can|cause[sd]?|if)\b[^.]{0,60}$", re.I)
# Which forecast moved: per-share earnings first, then profit, then anything else (sales, volumes).
_METRIC = ((3, re.compile(r"\b(EPS|earnings per (?:diluted )?share|per diluted share|A?FFO)\b", re.I)),
           (2, re.compile(r"\b(EBITDA|EBIT|earnings|operating income|profit)\b", re.I)))


def _reading(text: str, kind: str, m: re.Match) -> str:
    """kind, or "ignored" when the match is not a change of guidance."""
    if kind == "withdraw":
        return "ignored" if _HYPOTHETICAL.search(text[max(0, m.start() - 80):m.start()]) else kind
    around = text[max(0, m.start() - 30):m.end() + 30]
    # A long-term target or capital plan is not this year's guidance.
    tail = re.split(r"\.\s|[•▪◦●;]", text[m.end():m.end() + 30])[0]
    long_term = re.search(r"\blong[- ]term\b", m.group(0) + tail, re.I)
    if long_term or _REFERENCE.search(m.group(0)) \
            or _NOT_A_CHANGE[kind].search(around if kind == "lower" else m.group(0)):
        return "ignored"
    return kind


def _weight(text: str, m: re.Match) -> int:
    before = re.split(r"\.\s|[•▪◦●;]", text[max(0, m.start() - 60):m.start()])[-1]
    after = re.split(r"\.\s|[•▪◦●;]", text[m.end():m.end() + 60])[0]
    for span in (m.group(0), before + m.group(0) + after):
        for w, p in _METRIC:
            if p.search(span):
                return w
    return 1


def guidance_rule(text: str) -> int:
    """Rule-based guidance change. A withdrawal is negative. When a release raises one forecast
    and lowers another, the one closest to earnings per share decides; on a tie, the number of
    statements decides, and an even split is read as no change."""
    if any(_reading(text, "withdraw", m) == "withdraw" for m in _WITHDRAW.finditer(text)):
        return -1
    seen = {}
    for kind, pats in (("raise", (_RAISE, _RAISE2)), ("lower", (_LOWER, _LOWER2))):
        found = [_weight(text, m) for p in pats for m in p.finditer(text) if _reading(text, kind, m) == kind]
        seen[kind] = (max(found), found.count(max(found))) if found else (0, 0)
    return (seen["raise"] > seen["lower"]) - (seen["lower"] > seen["raise"])


_KEPT = re.compile(
    r"\b(reaffirm|reiterat|maintain|confirm|affirm|narrow|unchanged)\w*\b[^.]{0,100}?\b(guidance|outlook|forecast)"
    r"|\b(guidance|outlook|forecast)\b[^.]{0,60}?\b(reaffirm|reiterat|maintain|affirm|narrow|unchanged)", re.I)
# A forecast with a figure next to it; "Outlook Stable" is a credit rating, a quoted word is boilerplate.
_FORECAST = re.compile(
    r"\b(?:guidance|outlook|forecast)\b(?![,.]?[\"”])(?!\s*:?\s*\(?(?:stable|positive|negative))[\s\S]{0,300}?(?:\$\s?\d|\d\s?%)"
    r"|\b(?:expects?|anticipates?|projects?)\b[^.]{0,120}\b(?:full[- ]year|fiscal|quarter|20\d\d)\b[^.]{0,150}(?:\$\s?\d|\d\s?%)", re.I)


def guidance_status(text: str) -> str:
    """change: raised, lowered or withdrawn. kept: said to be maintained or narrowed.
    unread: the release gives forecasts (often a table) but no sentence says how they moved, so
    nothing can be concluded. none: no forecast in the release."""
    if guidance_rule(text) != 0:
        return "change"
    if _KEPT.search(text):
        return "kept"
    return "unread" if _FORECAST.search(text) else "none"


def _sentence(text: str, start: int, end: int) -> str:
    a = max(text.rfind(". ", 0, start), text.rfind("•", 0, start), start - 300)
    b = text.find(". ", end)
    b = len(text) if b < 0 else min(b + 1, end + 300)
    return " ".join(text[a + 1:b].split()).strip(" .•") + "."


def guidance_evidence(text: str) -> list[dict]:
    """Every sentence the guidance rule looked at, with how it was read, so a reader can check
    the label against the source. kind: raise, lower, withdraw, or ignored (a comparison)."""
    out, seen = [], set()
    for kind, pats in (("withdraw", [_WITHDRAW]), ("lower", [_LOWER, _LOWER2]), ("raise", [_RAISE, _RAISE2])):
        for p in pats:
            for m in p.finditer(text):
                k = _reading(text, kind, m)
                sent = _sentence(text, m.start(), m.end())
                if sent not in seen:
                    seen.add(sent)
                    out.append({"kind": k, "sentence": sent[:400]})
    return out[:8]


def strip_safe_harbor(text: str) -> str:
    """Drop the forward-looking-statements boilerplate: legally required, near-identical every
    quarter and full of negative words. Only a mention in the last 40% of the text is taken as
    the start of that section, since releases also mention the phrase in passing near the top."""
    hits = [m.start() for m in re.finditer(r"(?i)forward[- ]looking statements", text)]
    cut = [h for h in hits if h > 0.6 * len(text)]
    return text[: cut[0]] if cut else text


class LexiconScorer:
    name = "lexicon"

    def __init__(self) -> None:
        import pysentiment2 as ps

        self._lm = ps.LM()
        self._uncertain = {
            "uncertain", "uncertainty", "uncertainties", "may", "might", "could", "approximately",
            "believe", "risk", "risks", "volatility", "volatile", "depend", "depends", "assume",
        }

    def score(self, text: str) -> Score:
        text = strip_safe_harbor(text)
        tokens = self._lm.tokenize(text)
        s = self._lm.get_score(tokens)
        pos, neg = float(s["Positive"]), float(s["Negative"])
        tone = (pos - neg) / (pos + neg) if pos + neg else 0.0
        words = re.findall(r"[a-z]+", text.lower())
        unc = sum(w in self._uncertain for w in words) / max(len(words), 1)
        return Score(tone=tone, guidance=guidance_rule(text), uncertainty=unc, source=self.name)
