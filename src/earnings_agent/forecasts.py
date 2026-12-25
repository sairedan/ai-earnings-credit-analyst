"""Revenue, EBITDA and per-share forecasts read as numbers in a release, and their change since the last one.

Many releases give a range ("we expect second quarter revenue of $12.2 to $12.6 billion") without
saying whether it went up. The same line is read in the previous release: for the same period the
two midpoints are compared; for a new period there is nothing to compare with, and the forecast
itself is shown. Anything ambiguous is left out: a missing line is better than a wrong one.
These readings are shown on the page and never enter the bot's score, which was tested on the
sentences alone (scoring.guidance_rule).
"""
from __future__ import annotations

import re

_NUM = r"\$?\s?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
_UNIT = r"\s?(billion|million|bn|[BM]\b)?"
_LEAD = r"[\s:]*(?:\(\d\)\s*)?(?:(?:is|are|now|currently|to|be|in|the|a|of|range|ranging|within|from|between|expected|guidance|outlook|forecast|approximately|about|around|roughly|totaling|~)[\s:]+)*~?\s*"
_VALUE = re.compile(_LEAD + _NUM + _UNIT + r"(?:\s*(?:to|and|-|–|—|through)\s*(?:approximately\s+)?" + _NUM + _UNIT + r")?(?![\d.,]*\s*(?:%|percent|basis))(?!\d)", re.I)
_PERCENT = re.compile(_LEAD.replace("(?:is|", "(?:by|between|up|is|") + r"(-?\d{1,2}(?:\.\d+)?)\s?(?:%|percent)?(?:\s*(?:to|and|-|–|—)\s*(-?\d{1,2}(?:\.\d+)?)\s?(?:%|percent))?(?<=[%t])", re.I)
_NEXT = re.compile(r"\s*\$?\s?(\d[\d,]*(?:\.\d+)?)")
_PLUS_MINUS = re.compile(r"\s*,?\s*(?:plus or minus|\+/-|±)\s*" + _NUM + _UNIT + r"(\s*%)?", re.I)
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4}
_PERIOD = re.compile(
    r"\b(first|second|third|fourth)[- ](?:fiscal )?quarter(?:,? (?:of )?(?:the )?(?:fiscal )?(?:year )?(?:FY)?'?(20\d\d|\d\d)\b)?"
    r"|\bQ([1-4])[ -]?(?:of )?(?:fiscal )?(?:FY)?'?(20\d\d|\d\d)\b"
    r"|\b(?:full[- ](?:fiscal )?year|fiscal(?: year)?|FY)[ -]?(?:ending )?(?:of )?(?:fiscal )?(?:year )?'?(20\d\d|\d\d)\b"
    r"|(?<!\d, )(?<!\d,)\b(20\d\d) (?:full[- ]year |fiscal year |annual |financial )?(?:guidance|outlook|forecast)", re.I)
_METRIC = re.compile(
    r"\b(?P<rev>(?:total |net |consolidated )*(?:net )?(?:revenues?|net sales|sales))\b"
    r"|\b(?P<ebitda>adjusted EBITDA(?:X|re)?)\b"
    r"|\b(?P<ffo>(?:FFO|funds from operations|AFFO)(?: \([^)]{1,20}\))?(?:,? as adjusted,?)? per (?:diluted |common |basic )*(?:share|unit))\b"
    r"|\b(?P<growth>(?P<kind>organic |comparable |same[- ]store |constant[- ]currency |core )?(?:total |net |consolidated |reported )*(?:sales|revenues?) (?:growth|to (?:increase|grow|rise)))\b"
    r"|\b(?P<eps>(?:diluted |basic )?(?:net )?(?:earnings|income|loss|EPS)(?: \(loss\))?(?: per (?:diluted |common |ordinary |basic )*(?:share|unit))(?: \(?[\"“]?EPS[\"”]?\)?)?|(?:diluted )?EPS)\b", re.I)
_BEGIN = re.compile(r"\b(?:guidance|outlook|forecast|expects?|expected|anticipates?|estimates|projects|we are guiding)\b", re.I)
# Two sets of numbers side by side: which is the new one cannot be told from the flat text.
_OLD_NEW = re.compile(r"\b(?:prior|previous|previously|original|initial|former)\b(?:ly)?[^.]{0,25}(?:guidance|outlook|range|forecast|issued|provided)?", re.I)
# Not a forecast of the whole company's year or quarter, or a figure already achieved.
_SKIP = re.compile(r"(products?|services?|cloud|software|hardware|licens\w+|rental|operating|advertising|equipment|growth|increase|decrease|margin|percent|% of|segment|organic|recurring|subscription|impact|excluding|synerg|cost of|backlog|same[- ]store|comparable|incremental|deferred|per share of|headwind|tailwind|contribut\w+|run[- ]rate|annualized|capacity)\W*(?:\w+\W+){0,2}$", re.I)
_PAST = re.compile(r"\b(?:was|were|reports|record|compared (?:to|with)|reported|totaled|achieved|ended|exceeded|delivered|generated|above|versus|vs\.?)\b", re.I)


def _money(num: str, unit: str | None) -> float:
    k = {"b": 1e9, "m": 1e6}.get((unit or " ")[0].lower(), 1.0)
    return float(num.replace(",", "")) * k


def _period(m: re.Match, year_hint: int | None) -> str | None:
    q = _ORD.get((m[1] or "").lower()) or (int(m[3]) if m[3] else None)
    y = m[2] or m[4] or m[5] or m[6]
    y = (int(y) if len(y) == 4 else 2000 + int(y)) if y else year_hint
    return None if y is None else f"Q{q} {y}" if q else f"FY {y}"


def _around(text: str, m: re.Match, v: re.Match) -> str:
    a, b = text.rfind(". ", 0, m.start()), text.find(". ", v.end())
    return text[max(a + 2, m.start() - 220):min(b + 1 if b > 0 else len(text), v.end() + 120)].strip()


def _keep(out: dict, clash: set, key: tuple, low: float, high: float, sentence: str) -> None:
    if key in out and (abs(out[key]["low"] - low) > 0.002 * abs(low) or abs(out[key]["high"] - high) > 0.002 * abs(high)):
        clash.add(key)  # two different numbers for one line: one of them is something else
    out.setdefault(key, {"low": low, "high": high, "sentence": sentence})


def read(text: str, revenue: float | None = None, eps: float | None = None) -> dict:
    """{(metric, period): {low, high, sentence}} for revenue and EPS. `revenue`: the quarter just
    reported, in dollars: gives the unit of a bare number and throws out what cannot be the
    company's revenue."""
    text = re.sub(r"[\u200b\xa0\s]+", " ", text).replace("’", "'").replace("‘", "'").replace("‑", "-")
    out, clash = {}, set()
    # "9 % growth over fiscal 2026" names the year compared with, not the year forecast.
    against = re.compile(r"(?i)\b(?:over|than|from|versus|vs\.?|(?:compared|relative) (?:to|with)|with|to|in)(?: the| our| its)?(?: \w+)? $")
    periods = [p for p in _PERIOD.finditer(text) if not (against.search(text[max(0, p.start() - 28):p.start()]) and
               not re.search(r"(?i)\b(?:in|to) (?:the )?$", text[max(0, p.start() - 28):p.start()]))]
    # The quarter this release reports, named in its first lines: never a forecast.
    reported = next((p for p in periods if p.start() < 1500 and (p[1] or p[3])), None)
    reported = _period(reported, None) if reported else None
    for m in _METRIC.finditer(text):
        # "earnings per share for the fourth quarter of 2026 to be in the range of": the period
        # stands between the line and its number.
        within = re.match(r"\s*(?:\(\d\)\s*)?(?:for|in) (?:the |our |its )?", text[m.end():m.end() + 20])
        p0 = _PERIOD.match(text, m.end() + within.end()) if within else None
        at = p0.end() if p0 else m.end()
        v = (_PERCENT if m["growth"] else _VALUE).match(text, at)
        if v is None:
            continue
        before = text[max(0, m.start() - 420):m.start()]
        near = text[max(0, m.start() - 45):m.start()]
        begun = [b.start() for b in _BEGIN.finditer(before)]
        # The forecast verb may also sit between the metric and its number.
        inside = _BEGIN.search(v[0])
        if not begun and not inside:
            continue
        since = before[begun[-1]:] if begun else ""
        if _SKIP.search(near) or _PAST.search(since) or _OLD_NEW.search(before[-250:] + " " + text[m.end():v.end() + 90]):
            continue
        if re.search(r"(?i)\b(?:over|than|from)\b", near):
            continue
        # The closest period named before the metric; one named just after the number wins in a sentence.
        prior = [p for p in periods if m.start() - 420 <= p.start() and p.end() <= m.start()]
        after = [p for p in periods if v.end() <= p.start() <= v.end() + 25 and re.fullmatch(r"\s*(?:for|in) (?:the |our )?", text[v.end():p.start()])]
        if p0:
            chosen = p0
        elif after:
            chosen = after[0]
        elif re.match(r"(?i)\s*(?:for|in|during) (?:the |our )?(?:Q[1-4]|\w+ quarter|(?:fiscal )?20\d\d|full[- ]year)", text[v.end():v.end() + 40]):
            continue  # a period named without its year, or a past year
        elif prior:
            chosen = prior[-1]
            # Two period headings next to each other are two columns, not one forecast.
            if len(prior) > 1 and re.fullmatch(r"\W*(?:and\W+)?(?:Guidance|Outlook)?\W*", text[prior[-2].end():prior[-1].start()], re.I) and _period(prior[-1], 0) != _period(prior[-2], 0):
                continue
        else:
            continue
        years = [int(y) for p in periods for y in (p[2], p[4], p[5], p[6]) if y and len(y) == 4 and abs(p.start() - m.start()) < 1500]
        period = _period(chosen, max(set(years), key=years.count) if years and len(set(years)) == 1 else None)
        if period is None or period == reported or (reported or "").startswith("Q4") and period == "FY" + reported[2:]:
            continue
        # "Full-year outlook", with no year, after the quarter just named: which year is not said.
        if not after and re.search(r"(?i)\b(?:full[- ]year|annual|long[- ]term|quarter)\b(?! 20\d\d)", re.sub(_PERIOD, "", text[chosen.end():max(m.start(), chosen.end())])):
            continue
        if m["growth"]:
            low = float(v[1]); high = float(v[2]) if v[2] else low
            if high < low or high - low > 8 or abs(high) > 60:
                continue
            _keep(out, clash, ("growth_" + (m["kind"] or "total").strip().lower().replace(" ", "_").replace("-", "_"), period), low / 100, high / 100, _around(text, m, v))
            continue
        rev = m["rev"] is not None
        u1, u2 = v[2] or v[4], v[4] or v[2]
        low, high = _money(v[1], u1), _money(v[3], u2) if v[3] else None
        if high is None and (_NEXT.match(text, v.end()) and not _PLUS_MINUS.match(text, v.end())):
            # Two columns: low and high ends, or something else that cannot be told.
            n = _NEXT.match(text[v.end():v.end() + 40])
            if not re.search(r"(?i)\blow\b.{0,12}\bhigh\b", before[-400:]):
                continue
            high = _money(n[1], u1)
        if high is None:
            pm = _PLUS_MINUS.match(text, v.end())
            d = 0.0
            if pm:
                d = low * float(pm[1].replace(",", "")) / 100 if pm[3] else _money(pm[1], pm[2] or v[2])
            low, high = low - d, low + d
        if rev:
            # "in millions" tables: the scale that lands near the company's size.
            if not u1:
                if not revenue:
                    continue
                k = next((k for k in (1e6, 1e3) if low >= 20 and 0.4 <= low * k / (revenue * (4 if period[0] == "F" else 1)) <= 2.5), None)
                if k is None:
                    continue
                low, high = low * k, high * k
            if revenue and not 0.4 <= low / (revenue * (4 if period[0] == "F" else 1)) <= 2.5:
                continue
            metric = "revenue"
        elif m["ebitda"]:
            if not u1:
                k = next((k for k in (1e6, 1e3) if revenue and 0.03 <= low * k / (revenue * (4 if period[0] == "F" else 1)) <= 0.9), None)
                if k is None:
                    continue
                low, high = low * k, high * k
            metric = "ebitda_adjusted"
        else:
            if u1 or "$" not in v[0] or high > 2000 or (v[1].isdigit() and int(v[1]) > 1900):
                continue
            tag = text[max(0, m.start() - 40):m.start()]
            adjusted = re.search(r"(?i)adjusted|non-gaap|core|operating|normalized|\bffo\b", tag.split(".")[-1] + m[0])
            metric = "ffo_per_share" if m["ffo"] else "eps_adjusted" if adjusted else "eps"
            if m["ffo"] and re.search(r"(?i)\b(core|normalized|adjusted)\b|AFFO", tag.split(".")[-1] + m[0]):
                metric = "ffo_per_share_adjusted"
        if high < low or (low > 0 and high / low > 1.6):
            continue
        _keep(out, clash, (metric, period), low, high, _around(text, m, v))
    return {k: v for k, v in out.items() if k not in clash}


def compare(now: dict, before: dict) -> list[dict]:
    """One line per forecast: raised, lowered, kept, or new when the last release had no figure
    for that period. Beyond 20 % the two may not measure the same thing
    (a business sold, another definition): the forecast is shown with no comparison."""
    rows = []
    for (metric, period), v in now.items():
        old = before.get((metric, period))
        row = {"metric": metric, "period": period, **v, "change": None, "status": "new"}
        if old and metric.startswith("growth"):
            c = (v["low"] + v["high"] - old["low"] - old["high"]) / 2
            row.update(change=c, status="raised" if c > 0.0011 else "lowered" if c < -0.0011 else "kept", old_low=old["low"], old_high=old["high"])
        elif old and old["low"] + old["high"]:
            c = (v["low"] + v["high"]) / (old["low"] + old["high"]) - 1
            if (old["low"] + old["high"]) < 0 or abs(c) > 0.2:
                rows.append(row)
                continue
            step = 0.002 if metric == "revenue" else 0.004
            row.update(change=c, status="raised" if c > step else "lowered" if c < -step else "kept", old_low=old["low"], old_high=old["high"])
        rows.append(row)
    order = ["revenue", "growth_total", "growth_organic", "growth_comparable", "growth_same_store", "growth_constant_currency", "growth_core",
             "eps_adjusted", "ffo_per_share_adjusted", "ffo_per_share", "ebitda_adjusted", "eps"]
    return sorted(rows, key=lambda r: (r["period"][0] == "Q", order.index(r["metric"])))[:5]
