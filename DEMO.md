# 2-minute demo script

Record the screen with the Streamlit app open (`streamlit run app.py`) and `results/` ready from a real run.

**0:00–0:15 · The problem.** "A junior analyst spends two hours turning an earnings release into a note, and banks don't trust AI because it makes up numbers. I built an analyst that can't."

**0:15–0:55 · The product.** Type a ticker, pick the latest release, click *Write the note*.
- Point at the KPI "figures matching XBRL": "every number is checked against the company's own XBRL filing."
- Hover a key figure: "each line has the exact sentence it came from, with a link to the SEC."
- Point at the guidance row: "raised versus last quarter, with the old range."
- Point at the credit block: "leverage and coverage come straight from XBRL, no AI involved."
- Point at *Rejected by verification* (or the audit number): "anything the model can't source is thrown out. On ten releases from this quarter: 82 items, zero invented quotes, 23 of 25 figures match XBRL, and the two flags on GE are real: the release quotes continuing operations, XBRL the total." Open `docs/in_session/note_GE_20261020.html` to show the red flags.

**0:55–1:40 · The proof.** Show `results/event_study.png`, then the out-of-sample table.
- "Across 56,000 releases from 1,500 US companies since 2015, delisted ones included: guidance changes move the stock by about as much as the earnings surprise, and it happens on days 0 and 1."
- "Out of sample, with yearly refits, the text signals add to the earnings surprise (Clark-West p < 0.001)."
- "After day 1 there is nothing to trade: the long-short loses money after costs. The market prices it in two sessions."

**1:40–2:00 · Rigour.** "No look-ahead: day 0 from the EDGAR timestamp, only data filed before the release, the LLM tested only on releases after its training cutoff, a frozen prompt, and tests that check the pipeline finds a planted effect and nothing in random data. Code and one-page README on GitHub."

Tip: say the numbers from your own `results/` files; if the drift result is negative, say so, it is the credible answer.
