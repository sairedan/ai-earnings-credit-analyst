"""Streamlit demo: ticker -> one-page earnings & credit note.

    streamlit run app.py
"""
from __future__ import annotations

import os

import streamlit as st
import streamlit.components.v1 as components

# On Streamlit Community Cloud, settings come from the app's Secrets box.
try:
    for _k in ("EA_SEC_USER_AGENT", "ANTHROPIC_API_KEY", "EA_LLM_MODEL"):
        if _k in st.secrets and not os.environ.get(_k):
            os.environ[_k] = str(st.secrets[_k])
except Exception:  # no secrets file: plain local run
    pass

from earnings_agent import analyst, config, note, verify

st.set_page_config(page_title="AI earnings & credit analyst", layout="wide")
st.title("AI earnings & credit analyst")
st.caption("Reads the SEC filings, writes a one-page note, and checks every number against XBRL.")

if not config.SEC_USER_AGENT:
    st.warning("Set EA_SEC_USER_AGENT='Your Name your@email' before starting (the SEC requires it).")

col1, col2, col3 = st.columns([1, 2, 1])
ticker = col1.text_input("Ticker", "MSFT").strip().upper()


@st.cache_data(show_spinner=False)
def list_releases(t: str):
    _, f = analyst.releases(t)
    return f.iloc[::-1].head(16)


accession = None
if ticker:
    try:
        rel = list_releases(ticker)
        labels = {f"{r.filed:%Y-%m-%d %H:%M} · {r.accessionNumber}": r.accessionNumber for r in rel.itertuples()}
        accession = labels[col2.selectbox("Earnings release (8-K item 2.02)", list(labels))]
    except Exception as exc:
        col2.error(f"Could not list filings: {exc}")
has_key = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
use_llm = col3.toggle("Use Claude", value=has_key, disabled=not has_key,
                      help="Off: XBRL figures and ratios, dictionary tone, rule-based guidance; no API cost."
                      + ("" if has_key else " No API key set, so this version runs without Claude."))

if accession and st.button("Write the note", type="primary"):
    with st.spinner("Reading the filings and checking the numbers..."):
        report = analyst.analyse(ticker, accession, use_llm=use_llm)
    s = verify.summary(report.checks)
    a, b, c = st.columns(3)
    if report.extraction:
        a.metric("Figures matching XBRL", f"{s['figures_verified']}/{s['figures_checked_vs_xbrl']}")
        b.metric("Items rejected (quote not found)", s["items_quote_not_found"])
    else:
        a.metric("Figures read from XBRL", len(report.xbrl_figures))
        b.metric("Guidance (rules)", {1: "raised", -1: "lowered", 0: "no change"}.get(report.guidance_rule, "n/a"))
    c.metric("Credit alerts", len(report.credit.alerts) if report.credit else 0)
    html = note.render(report)
    components.html(html, height=1150, scrolling=True)
    st.download_button("Download the note (HTML, print to PDF)", html, file_name=f"note_{ticker}.html", mime="text/html")
    st.download_button("Download the extraction and checks (JSON)", analyst.to_json(report),
                       file_name=f"extraction_{ticker}.json", mime="application/json")
    with st.expander("Every check"):
        st.dataframe([c.as_dict() for c in report.checks], use_container_width=True)
