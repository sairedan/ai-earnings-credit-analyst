"""Dictionary scorer: Loughran-McDonald finance word lists + rules for guidance.

Free, deterministic and with no look-ahead risk, so it is the baseline every LLM claim is
tested against. The LLM extractor lives in extract.py.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass


_RAISE = re.compile(r"\b(rais(?:es|ed|ing)|increas(?:es|ed|ing)|lift(?:s|ed)|boost(?:s|ed))\b[^.]{0,80}\b(guidance|outlook|forecast)", re.I)
_RAISE2 = re.compile(r"\b(guidance|outlook|forecast)\b[^.]{0,40}\b(rais|increas)", re.I)
_LOWER = re.compile(r"\b(lower(?:s|ed|ing)?|reduc(?:es|ed|ing)|cut(?:s|ting)?|narrow(?:s|ed)? (?:the )?(?:top|upper) end)\b[^.]{0,80}\b(guidance|outlook|forecast)", re.I)
_LOWER2 = re.compile(r"\b(guidance|outlook|forecast)\b[^.]{0,40}\b(lower|reduc|cut)", re.I)
_WITHDRAW = re.compile(r"\b(withdr[ae]w|suspend(?:s|ed)?)\b[^.]{0,60}\b(guidance|outlook)", re.I)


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
_REFERENCE = re.compile(r"\b(relative to|compared (?:to|with)|versus|vs\.?|than|from (?:its|our|the) (?:prior|previous))\b", re.I)


def _hits(text: str, *patterns: re.Pattern) -> bool:
    return any(not _REFERENCE.search(m.group(0)) for p in patterns for m in p.finditer(text))


def guidance_rule(text: str) -> int:
    """Rule-based guidance change. Negative signals win ties: firms rarely say 'cut'."""
    if _WITHDRAW.search(text) or _hits(text, _LOWER, _LOWER2):
        return -1
    if _hits(text, _RAISE, _RAISE2):
        return 1
    return 0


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
                k = "ignored" if kind != "withdraw" and _REFERENCE.search(m.group(0)) else kind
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
