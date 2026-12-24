"""SEC EDGAR client: earnings press releases (8-K item 2.02) and quarterly EPS (XBRL).

Everything is cached on disk so that a second run makes no network calls.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

import pandas as pd
import requests
from bs4 import BeautifulSoup

from . import config

_last_call = 0.0
_lock = threading.Lock()


def _get(url: str) -> bytes:
    """GET with the SEC's required User-Agent, rate limiting and a disk cache."""
    global _last_call
    cache = config.CACHE_DIR / "sec" / re.sub(r"[^A-Za-z0-9._-]", "_", url.split("://", 1)[1])
    if cache.exists():
        return cache.read_bytes()
    if not config.SEC_USER_AGENT:
        raise RuntimeError(
            "Set EA_SEC_USER_AGENT to 'Your Name your@email' (the SEC requires it)."
        )
    with _lock:  # threads share one rate limit: requests start at most SEC_MAX_REQ_PER_SEC per second
        wait = 1.0 / config.SEC_MAX_REQ_PER_SEC - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        _last_call = time.time()
    resp = requests.get(url, headers={"User-Agent": config.SEC_USER_AGENT}, timeout=30)
    if resp.status_code == 429:  # slowed down by the SEC: back off once
        time.sleep(10)
        resp = requests.get(url, headers={"User-Agent": config.SEC_USER_AGENT}, timeout=30)
    resp.raise_for_status()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(resp.content)
    return resp.content


def company_info(cik: int) -> dict:
    """Name, SIC industry code and exchange tickers from the submissions file."""
    sub = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    return {"name": sub.get("name", ""), "sic": int(sub.get("sic") or 0),
            "sic_description": sub.get("sicDescription", ""), "tickers": sub.get("tickers", [])}


def ticker_to_cik(ticker: str) -> int:
    data = json.loads(_get("https://www.sec.gov/files/company_tickers.json"))
    for row in data.values():
        if row["ticker"].upper() == config.yahoo_symbol(ticker.upper()):
            return int(row["cik_str"])
    raise KeyError(f"Unknown ticker {ticker}")


@dataclass
class Release:
    ticker: str
    cik: int
    accession: str
    filed: pd.Timestamp       # acceptance time, US/Eastern
    url: str
    text: str


def earnings_8k_filings(cik: int) -> pd.DataFrame:
    """All 8-K filings with item 2.02 (Results of Operations) for one company."""
    sub = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    frames = [pd.DataFrame(sub["filings"]["recent"])]
    for extra in sub["filings"].get("files", []):
        frames.append(pd.DataFrame(json.loads(_get(f"https://data.sec.gov/submissions/{extra['name']}"))))
    df = pd.concat(frames, ignore_index=True)
    df = df[(df["form"] == "8-K") & df["items"].fillna("").str.contains("2.02")]
    # acceptanceDateTime is UTC ("...Z"); the market clock is New York time.
    df["filed"] = pd.to_datetime(df["acceptanceDateTime"], utc=True).dt.tz_convert("America/New_York")
    return df[["accessionNumber", "filed", "primaryDocument"]].sort_values("filed").reset_index(drop=True)


def _html_to_text(raw: bytes) -> str:
    """Visible text of an HTML filing. lxml is ~50x faster than BeautifulSoup's pure-Python
    parser on large SEC exhibits; BeautifulSoup stays as the fallback for malformed files."""
    try:
        import lxml.html
        root = lxml.html.document_fromstring(raw)
        for bad in root.xpath("//script|//style"):
            bad.drop_tree()
        text = " ".join(root.itertext())
    except Exception:
        soup = BeautifulSoup(raw, "html.parser")
        for tag in soup(["script", "style"]):
            tag.decompose()
        text = soup.get_text(" ")
    return re.sub(r"\s+", " ", text).strip()


def pick_exhibit(items: list[dict], primary: str) -> str:
    """The press release file in an 8-K folder. Usually named ex99..., but some filers use
    their own names (e.g. 'livef8k3q26991.htm'), so fall back to any '99' in the name, then
    to the largest HTML document that is not the cover page or an XBRL viewer page."""
    htm = [i for i in items if i["name"].lower().endswith((".htm", ".html", ".txt"))
           and i["name"] != primary and not re.match(r"(?i)^r\d+\.htm$", i["name"])
           and "index" not in i["name"].lower() and not i["name"].lower().endswith(".txt")]
    for pattern in (r"(?i)ex-?99", r"99"):
        hits = sorted(i["name"] for i in htm if re.search(pattern, i["name"]))
        if hits:
            return hits[0]
    if htm:
        return max(htm, key=lambda i: int(i.get("size") or 0))["name"]
    return primary


def fetch_release(ticker: str, cik: int, accession: str, filed: pd.Timestamp, primary: str) -> Release:
    """Download the press release (exhibit 99.x) attached to an 8-K."""
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}"
    index = json.loads(_get(f"{folder}/index.json"))
    items = index["directory"]["item"]
    doc = pick_exhibit(items, primary)
    url = f"{folder}/{doc}"
    return Release(ticker, cik, accession, filed, url, _html_to_text(_get(url)))


def missing_facts(cik: int, facts: dict, last: int = 6) -> dict:
    """Add to a companyfacts answer the recent 10-Q / 10-K it lacks, read from the filings' own XBRL.

    Since spring 2026 the SEC database omits reports filed jointly with a subsidiary (Duke,
    Prologis and most utilities), which left those companies with accounts two quarters old."""
    gaap = facts.setdefault("facts", {}).setdefault("us-gaap", {})
    known = {x["accn"] for body in gaap.values() for rows in body["units"].values() for x in rows}
    sub = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    df = pd.DataFrame(sub["filings"]["recent"])
    df = df[df["form"].isin(["10-Q", "10-K"])].head(last)
    for r in df[~df["accessionNumber"].isin(known)].itertuples():
        if not r.primaryDocument.endswith(".htm"):
            continue
        url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{r.accessionNumber.replace('-', '')}/{r.primaryDocument[:-4]}_htm.xml"
        try:
            rows = _instance_facts(_get(url), cik)
        except (requests.RequestException, ElementTree.ParseError):
            continue
        for concept, unit, start, end, val in rows:
            row = {"end": end, "val": val, "accn": r.accessionNumber, "form": r.form, "filed": r.filingDate}
            if start:
                row["start"] = start
            gaap.setdefault(concept, {"units": {}})["units"].setdefault(unit, []).append(row)
    return facts


def _instance_facts(raw: bytes, cik: int) -> list[tuple]:
    """(concept, unit, start, end, value) of the company-wide us-gaap figures of one filing:
    contexts with a dimension (a segment, a subsidiary) are left out."""
    root = ElementTree.fromstring(raw)
    ns = "{http://www.xbrl.org/2003/instance}"
    contexts, units = {}, {}
    for c in root.iter(f"{ns}context"):
        ident = c.find(f"{ns}entity/{ns}identifier")
        if int(ident.text) != cik or c.find(f"{ns}entity/{ns}segment") is not None or c.find(f"{ns}scenario") is not None:
            continue
        p = c.find(f"{ns}period")
        inst = p.findtext(f"{ns}instant")
        contexts[c.get("id")] = (None, inst.strip()[:10]) if inst else (p.findtext(f"{ns}startDate", "").strip()[:10], p.findtext(f"{ns}endDate", "").strip()[:10])
    for u in root.iter(f"{ns}unit"):
        units[u.get("id")] = "/".join(m.text.strip().split(":")[-1] for m in u.iter(f"{ns}measure"))
    out, seen = [], set()
    for e in root:
        uri, _, concept = e.tag[1:].partition("}")
        ctx, unit = contexts.get(e.get("contextRef")), units.get(e.get("unitRef"))
        if "/us-gaap/" not in uri or not ctx or not unit or not (e.text or "").strip():
            continue
        # The same figure can appear rounded in the text and exact in the tables: keep the first.
        if (concept, unit, *ctx) in seen:
            continue
        try:
            out.append((concept, unit, *ctx, float(e.text)))
        except ValueError:
            continue
        seen.add((concept, unit, *ctx))
    return out


def periodic_report(cik: int, period_end, window_days: int = 7) -> dict | None:
    """The 10-Q or 10-K whose report date is the given fiscal period end."""
    sub = json.loads(_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))
    df = pd.DataFrame(sub["filings"]["recent"])
    df = df[df["form"].isin(["10-Q", "10-K"])].copy()
    df["reportDate"] = pd.to_datetime(df["reportDate"], errors="coerce")
    df = df[(df["reportDate"] - pd.Timestamp(period_end)).abs() <= pd.Timedelta(days=window_days)]
    if df.empty:
        return None
    r = df.sort_values("filingDate").iloc[0]
    url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{r['accessionNumber'].replace('-', '')}/{r['primaryDocument']}"
    return {"form": r["form"], "filed": r["filingDate"], "accession": r["accessionNumber"], "url": url,
            "text": _html_to_text(_get(url))}


def liquidity_section(report_text: str, max_chars: int = 40_000) -> str:
    """'Liquidity and Capital Resources' part of MD&A: debt, maturities, covenants, cash.
    Takes the last match, because the table of contents mentions the title first."""
    starts = [m.start() for m in re.finditer(r"(?i)liquidity and capital resources", report_text)]
    if not starts:
        return ""
    usable = [s for s in starts if len(report_text) - s > 2000]
    start = usable[-1] if usable else starts[0]
    body = report_text[start:]
    stop = re.search(r"(?i)(item\s*3\.?\s*quantitative and qualitative|item\s*7a\.?|critical accounting (?:policies|estimates))", body[200:])
    return body[: (stop.start() + 200) if stop else max_chars][:max_chars]
