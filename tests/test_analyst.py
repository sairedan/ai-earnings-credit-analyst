"""End-to-end note generation, offline: EDGAR is replaced by fixtures, Claude by a stub."""
import json
from types import SimpleNamespace

import pandas as pd
import pytest

from earnings_agent import analyst, credit, note, sec, verify, xbrl
from earnings_agent.extract import CreditSignal, Extraction, Figure, Guidance, RedFlag, anonymise

CIK = 1234

RELEASE = """<html><body><p>ACME CORP REPORTS THIRD QUARTER RESULTS</p>
<p>Revenue was $1.25 billion, up 8% year over year.</p>
<p>Net income was $210.0 million and diluted earnings per share were $1.05.</p>
<p>Adjusted EPS was $1.20.</p>
<p>Acme raises its full-year revenue guidance to $4.9 billion to $5.0 billion, from $4.7 billion to $4.8 billion.</p>
<p>During the quarter we repaid $300 million of senior notes due 2026.</p>
<p>We are pleased with the strong momentum across every segment.</p>
<p>Forward-looking statements: this release contains risks and uncertainties that may cause losses.</p>
""" + "<p>Table filler.</p>" * 120 + "</body></html>"


def facts():
    def q(concept, rows, unit="USD"):
        return {concept: {"units": {unit: rows}}}

    def dur(start, end, val, filed="2024-11-01", form="10-Q"):
        return {"start": start, "end": end, "val": val, "accn": "0001234-24-000010", "form": form, "filed": filed, "fy": 2024, "fp": "Q3"}

    def inst(end, val, filed="2024-11-01"):
        return {"end": end, "val": val, "accn": "0001234-24-000010", "form": "10-Q", "filed": filed, "fy": 2024, "fp": "Q3"}

    g = {}
    ends = pd.date_range("2022-03-31", "2024-09-30", freq="QE")
    for i, e in enumerate(ends):
        s = (e - pd.offsets.QuarterEnd(1) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")
        filed = (e + pd.Timedelta(days=35)).strftime("%Y-%m-%d")
        for concept, val in [("Revenues", 1.0e9 + 2.5e7 * i), ("NetIncomeLoss", 1.6e8 + 5e6 * i),
                             ("OperatingIncomeLoss", 2.5e8), ("DepreciationDepletionAndAmortization", 5e7),
                             ("InterestExpense", 2e7)]:
            g.setdefault(concept, {"units": {"USD": []}})["units"]["USD"].append(dur(s, e.strftime("%Y-%m-%d"), val, filed))
        g.setdefault("EarningsPerShareDiluted", {"units": {"USD/shares": []}})["units"]["USD/shares"].append(
            dur(s, e.strftime("%Y-%m-%d"), 0.80 + 0.025 * i, filed))
        for concept, val in [("LongTermDebtNoncurrent", 2.0e9), ("LongTermDebtCurrent", 3.0e8),
                             ("CashAndCashEquivalentsAtCarryingValue", 5.0e8)]:
            g.setdefault(concept, {"units": {"USD": []}})["units"]["USD"].append(inst(e.strftime("%Y-%m-%d"), val, filed))
    # Make the last quarter match the release exactly.
    g["Revenues"]["units"]["USD"][-1]["val"] = 1.25e9
    g["NetIncomeLoss"]["units"]["USD"][-1]["val"] = 2.1e8
    g["EarningsPerShareDiluted"]["units"]["USD/shares"][-1]["val"] = 1.05
    return {"entityName": "ACME CORP", "facts": {"us-gaap": g}}


def install_fake_edgar(monkeypatch):
    sub = {"name": "ACME CORP", "sic": "3570", "sicDescription": "Computer hardware", "tickers": ["ACME"],
           "filings": {"recent": {
               "form": ["8-K", "10-Q", "8-K"], "items": ["2.02,9.01", "", "2.02,9.01"],
               "acceptanceDateTime": ["2024-07-25T20:05:00.000Z", "2024-11-01T21:00:00.000Z", "2024-10-24T20:05:00.000Z"],
               "accessionNumber": ["0001234-24-000005", "0001234-24-000010", "0001234-24-000009"],
               "primaryDocument": ["a8k.htm", "q3.htm", "b8k.htm"], "filingDate": ["2024-07-25", "2024-11-01", "2024-10-24"],
               "reportDate": ["", "2024-09-30", ""]}, "files": []}}
    pages = {
        "www.sec.gov/files/company_tickers.json": {"0": {"cik_str": CIK, "ticker": "ACME", "title": "Acme"}},
        f"data.sec.gov/submissions/CIK{CIK:010d}.json": sub,
        f"data.sec.gov/api/xbrl/companyfacts/CIK{CIK:010d}.json": facts(),
    }
    for acc in ("000123424000005", "000123424000009"):
        pages[f"www.sec.gov/Archives/edgar/data/{CIK}/{acc}/index.json"] = {"directory": {"item": [{"name": "ex99-1.htm"}]}}
        pages[f"www.sec.gov/Archives/edgar/data/{CIK}/{acc}/ex99-1.htm"] = RELEASE
    pages[f"www.sec.gov/Archives/edgar/data/{CIK}/000123424000010/q3.htm"] = (
        "<p>Liquidity and Capital Resources</p><p>We were in compliance with all covenants.</p>" + "<p>x</p>" * 600)

    def fake_get(url):
        key = url.split("://", 1)[1]
        if key not in pages:
            raise KeyError(key)
        v = pages[key]
        return (v if isinstance(v, str) else json.dumps(v)).encode()

    monkeypatch.setattr(sec, "_get", fake_get)


@pytest.fixture
def edgar(monkeypatch):
    install_fake_edgar(monkeypatch)


def good_extraction(fake_eps=1.05):
    return Extraction(
        summary="Revenue grew 8% and full-year guidance was raised.",
        figures=[
            Figure(metric="revenue", label="Revenue", period="current_quarter", value=1.25e9, basis="gaap",
                   quote="Revenue was $1.25 billion, up 8% year over year."),
            Figure(metric="eps_diluted", label="Diluted EPS", period="current_quarter", value=fake_eps, basis="gaap",
                   quote="Net income was $210.0 million and diluted earnings per share were $1.05."),
            Figure(metric="eps_diluted", label="Adjusted EPS", period="current_quarter", value=1.20, basis="non_gaap",
                   quote="Adjusted EPS was $1.20."),
            Figure(metric="net_income", label="Net income", period="current_quarter", value=3.0e8, basis="gaap",
                   quote="Net income was $300 million."),  # invented: not in the text
        ],
        guidance=[Guidance(metric="revenue", period="fiscal 2024", direction="raised", low=4.9e9, high=5.0e9,
                           previous_low=4.7e9, previous_high=4.8e9,
                           quote="the Company raises its full-year revenue guidance to $4.9 billion to $5.0 billion")],
        credit=[CreditSignal(topic="debt_repayment", assessment="positive", summary="Repaid $300M of notes.",
                             quote="During the quarter we repaid $300 million of senior notes due 2026.")],
        red_flags=[RedFlag(summary="Invented flag", quote="Liquidity is at risk of a covenant breach.")],
        tone=0.6, tone_quote="We are pleased with the strong momentum across every segment.",
        uncertainty=0.2, text_surprise=0.5,
    )


class StubClient:
    def __init__(self, ex):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))
        self._ex = ex

    def _parse(self, **kw):
        self.calls.append(kw)
        return SimpleNamespace(stop_reason="end_turn", parsed_output=self._ex)


def test_xbrl_quarter_and_credit(edgar):
    store = xbrl.FactStore.load(CIK)
    assert store.quarter("revenue", "2024-09-30").value == 1.25e9
    m = credit.metrics(store, "2024-09-30")
    assert m.debt == pytest.approx(2.3e9) and m.ebitda_ttm == pytest.approx(1.2e9)
    assert m.leverage == pytest.approx(2.3e9 / 1.2e9) and m.coverage == pytest.approx(12.5)
    # As of the release day (24 Oct 2024) the Q3 facts (filed 4 Nov) are not usable yet.
    assert store.quarter("revenue", "2024-09-30", as_of=pd.Timestamp("2024-10-24 16:05", tz="America/New_York")) is None


def test_ytd_differencing(edgar):
    raw = facts()
    rows = raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
    # Replace Q2 2024 with a 6-month YTD figure: the store must derive Q2 = 6M - Q1.
    q1 = next(r for r in rows if r["end"] == "2024-03-31")
    q2 = next(r for r in rows if r["end"] == "2024-06-30")
    q2.update({"start": q1["start"], "val": q1["val"] + q2["val"]})
    store = xbrl.FactStore(CIK, raw)
    f = store.quarter("revenue", "2024-06-30")
    assert f.derived and f.value == pytest.approx(q2["val"] - q1["val"])


def test_verification_catches_invented_items(edgar):
    store = xbrl.FactStore.load(CIK)
    text = sec._html_to_text(RELEASE.encode())
    checks = verify.verify(good_extraction(fake_eps=1.15), text, store, "2024-09-30")
    by_label = {c.label: c.status for c in checks if c.kind == "figure"}
    assert by_label["Revenue"] == "verified"
    assert by_label["Diluted EPS"] == "quote_not_found"     # 1.15 is not in its quote
    assert by_label["Adjusted EPS"] == "non_gaap"
    assert by_label["Net income"] == "quote_not_found"      # quote invented
    assert [c.status for c in checks if c.kind == "red_flag"] == ["quote_not_found"]


def test_mismatch_vs_xbrl(edgar):
    raw = facts()
    raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"][-1]["val"] = 1.30e9
    store = xbrl.FactStore(CIK, raw)
    text = sec._html_to_text(RELEASE.encode())
    c = verify.check_figure(good_extraction().figures[0], text, store, "2024-09-30")
    assert c.status == "mismatch" and c.xbrl_value == 1.30e9


def test_note_end_to_end(edgar, tmp_path, monkeypatch):
    monkeypatch.setattr("earnings_agent.config.CACHE_DIR", tmp_path)
    from earnings_agent.extract import Extractor

    stub = StubClient(good_extraction())
    r = analyst.analyse("ACME", extractor=Extractor(model="stub", client=stub))
    assert r.quarter_end == pd.Timestamp("2024-09-30")
    s = verify.summary(r.checks)
    assert s["figures_verified"] == 2 and s["items_quote_not_found"] == 2
    # The company name never reaches the model, and the previous release's guidance does.
    sent = stub.calls[-1]["messages"][0]["content"]
    assert "ACME" not in sent.upper().replace("THE COMPANY", "")
    assert "previous_guidance" in sent and "4900000000" in sent
    html = note.render(r)
    alerts = html.split("<h2>Alerts</h2>")[1].split("</ul>")[0]
    key_figures = html.split("<h2>Key figures</h2>")[1].split("</table>")[0]
    assert "Matches XBRL" in key_figures and "$300.00M" not in key_figures   # invented figure kept out
    assert "Invented flag" not in alerts and "Invented flag" in html.split("Rejected by verification")[1]
    assert "Repaid $300M" in html
    assert [c.status for c in r.checks if c.kind == "guidance"] == ["quote_ok"]  # masked quote still found
    # Cached: a second run makes no new model call.
    n = len(stub.calls)
    analyst.analyse("ACME", extractor=Extractor(model="stub", client=stub))
    assert len(stub.calls) == n


def test_anonymise():
    assert "Apple" not in anonymise("Apple Inc. reported. APPLE said. Pineapple stays.", ["Apple Inc.", "Apple"])
    assert "Pineapple" in anonymise("Pineapple stays.", ["Apple"])


def test_rounded_figures_match_within_their_precision(edgar):
    raw = facts()
    raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"][-1]["val"] = 1.2549e9   # release says $1.25 billion
    store = xbrl.FactStore(CIK, raw)
    text = sec._html_to_text(RELEASE.encode())
    assert verify.check_figure(good_extraction().figures[0], text, store, "2024-09-30").status == "verified"
    raw["facts"]["us-gaap"]["Revenues"]["units"]["USD"][-1]["val"] = 1.2600e9   # outside the rounding
    store = xbrl.FactStore(CIK, raw)
    assert verify.check_figure(good_extraction().figures[0], text, store, "2024-09-30").status == "mismatch"
