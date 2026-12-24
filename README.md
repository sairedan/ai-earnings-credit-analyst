# AI earnings & credit analyst, validated by the market

**Live site:** https://sairedan.github.io/ai-earnings-credit-analyst/ (updated every weekday)

**One sentence:** an agent reads a company's official SEC filings (earnings press release, 10-Q/10-K, XBRL data), writes a one-page analyst note in which every number is quoted and checked against XBRL, and an out-of-sample event study measures whether the signals it extracts (guidance revisions, management tone, credit deterioration) explain the stock's reaction beyond the plain earnings surprise.

French version: [README.fr.md](README.fr.md)

## What it does

| Step | How | File |
|---|---|---|
| Collect | 8-K item 2.02 (press release = exhibit 99), the quarter's 10-Q/10-K (liquidity section), XBRL company facts, from the free SEC API with the filing's acceptance timestamp | `sec.py`, `xbrl.py` |
| Extract | Claude fills a fixed JSON schema: figures, guidance (raised / lowered / maintained vs the previous release), tone, credit signals, red flags. **Every item carries its verbatim source sentence.** Company name and ticker are masked first. | `extract.py` |
| Verify | (1) each quote must be found in the filing, (2) each GAAP figure must match XBRL within 0.5% (EPS ±$0.01). Failing items are rejected and listed, never shown as facts. | `verify.py` |
| Credit | Debt, net debt, EBITDA (TTM), leverage, interest coverage, debt due in 12 months, year-on-year changes and alerts, computed from XBRL only | `credit.py` |
| Note | One A4 page, HTML (print to PDF), clickable sources; Streamlit app: ticker → note | `note.py`, `app.py` |
| Prove | Event study on 1,500–5,000 releases: abnormal return days 0 to +1 and +2 to +20, net of the market and of the sector ETF | `dataset.py`, `evaluate.py` |

![Sample note](docs/note_sample.png)

## The test, and why it can be trusted

- **No look-ahead.** Day 0 comes from the EDGAR acceptance time (after 16:00 New York → next session). Credit ratios use only XBRL facts filed *before* the release day. SUE uses only past quarters in its denominator, and each quarter keeps one release, the results themselves: an earlier filing (Tesla's deliveries) no longer carries a surprise published three weeks later. That fix moved the 0-2 / 8-10 buckets from -1.26 / +1.31 % to -1.25 / +1.31 %.
- **Out of sample.** Walk-forward OLS refitted each year (or quarter) on events whose return window had fully closed; winsorising and z-scores fitted on the training window only.
- **Robust inference.** One rank IC and one long-short return per calendar quarter, Newey-West t-stats; permutation p-value (scores shuffled within quarter); Clark-West test that text signals add to SUE; in-sample regression with standard errors clustered by date and by firm.
- **Costs.** Long-short top vs bottom third reported net of 10 bps per leg round trip (`EA_COST_BPS`). Only the +2 to +20 window is tradable; the 0 to +1 window is shown for information.
- **Memory look-ahead.** An LLM may remember how a stock moved after releases older than its training cutoff, so the headline LLM result uses `test --after <cutoff>` (releases the model cannot have seen). The dictionary baseline (Loughran-McDonald) has no such risk.
- **Frozen prompt.** `PROMPT_VERSION` is a hash of instructions and schema, stored with every extraction and in the note footer.
- **The pipeline is tested**: it finds an effect planted in synthetic data, finds nothing in a null world, never trains on the future, and rejects invented quotes and numbers.

## Results (dictionary + credit, no LLM)

**56,153 earnings releases from 1,530 US companies, 2015 to Dec 2026**: every S&P 500 member since 2015 (812 firms, 764 matched to SEC filings, including 257 that later left the index; [`universe/sp500.csv`](universe/sp500.csv), membership from [fja05680/sp500](https://github.com/fja05680/sp500)) and 956 US mid caps worth $2-12 bn today. Abnormal returns net of the sector ETF; walk-forward refitted yearly; long-short net of 10 bps a leg. Tables in [`docs/size/`](docs/size/).

| Out of sample | S&P 500 | Mid caps |
|---|---|---|
| Releases with returns | 20,083 | 29,316 |
| Days 0 to +1, SUE only: mean rank IC (NW t) | 0.086 (11.0) | 0.114 (13.1) |
| Days 0 to +1, SUE + text: mean rank IC (NW t) | 0.102 (10.7) | 0.131 (14.0) |
| Text adds to SUE? Clark-West p | **< 0.001** | **< 0.001** |
| Days +2 to +20, SUE only: mean rank IC (NW t) | 0.034 (2.1) | 0.005 (0.4) |
| Days +2 to +20, long-short net per quarter | +18 bps (t 0.8) | **−36 bps** (t −1.3) |

- **Text matters beyond the surprise, more so in mid caps.** Guidance and tone add to the earnings surprise in both universes, and the 2-day reaction is more predictable in smaller, less-followed firms.
- **The post-earnings drift is gone.** In the S&P 500 the surprise still ranks later returns a little (IC t = 2.1), but a long-short cannot earn it after costs; in mid caps there is nothing. The market prices the news within two sessions.
- **The bot's 0-10 score** (rank of the predicted 2-day reaction) sorts releases cleanly out of sample: scores 8-10 were followed by about +1.3% on average over two days and rose 59% of the time; scores 0-2 by about −1.2%, rising 45% of the time.
- **Credit ratios add little** to the 2-day reaction.
- Caveats: Yahoo has no prices for many delisted firms (2,266 of 5,067 departed-firm releases have returns), and the mid-cap list is today's, so it carries survivorship bias.

The first version of the study (80 large caps, 3,805 releases) is kept in [`docs/real/`](docs/real/); its conclusions match.

![Event study](docs/real/event_study.png)

The pipeline itself is validated on synthetic data with planted effects in [`docs/synthetic/`](docs/synthetic/).

## AI extraction check (10 recent releases, Oct–Nov 2026)

To keep the project free, the extraction for this check was done by Claude (Opus 5.5) in a chat session, filling the same frozen schema and prompt by hand, then run through the exact same verification and note code ([`demo/in_session_extractions.py`](demo/in_session_extractions.py)). The API path (`extract.py`) is unchanged and runs the same way with credentials. All releases postdate the model's training cutoff.

| AAPL, CAT, DUK, F, GE, INTC, KO, PFE, WMT, XOM | Result |
|---|---|
| Items extracted (figures, guidance, credit signals, red flags) | 82 |
| Items whose quote is not in the filing (rejected) | **0** |
| Figures checkable against XBRL | 25 of 37 |
| Figures matching XBRL (0.5% or stated rounding) | **23 of 25** |
| Mismatches flagged | 2, both GE |

Both GE flags are real catches of a definition gap, not typos: the release's "Profit (GAAP) $2.8B" and "Continuing EPS $2.32" are continuing operations, while XBRL `NetIncomeLoss` ($2.29B) and diluted EPS ($2.20) include discontinued operations. The note shows them in red instead of passing them silently. Notes, JSON and the per-item audit file are in [`docs/in_session/`](docs/in_session/); fill the `human_ok` column of `audit.csv` and run `earnings-agent audit score` for the human-checked error rate. The 3,800-release LLM panel (`build --llm`) needs paid API credits and was not run.

## Run it

```bash
pip install -e ".[llm,dev]"   # Python 3.10+
export EA_SEC_USER_AGENT="Your Name your@email"   # required by the SEC
ant auth login                # or set ANTHROPIC_API_KEY (only for the LLM steps)

earnings-agent note MSFT                                   # one note -> results/note_MSFT_*.html
streamlit run app.py                                       # the demo app
earnings-agent build --start 2019-01-01 --end 2025-12-31 --llm   # event panel, 80 large caps by default
earnings-agent test                                        # in-sample + out-of-sample tables and charts
earnings-agent audit sample --n 50 && earnings-agent audit score  # error rate vs your hand checks
earnings-agent demo --synthetic                            # everything offline in 10 s
pytest
```

LLM cost for ~3,000 releases (~15k tokens in, ~1.5k out each): about $270 with Claude Opus 5.5 (default), $135 with Sonnet 5.5, under $10 with Haiku 5.5; set `EA_LLM_MODEL`, and pick using `audit score`. Everything is cached: a rerun costs nothing.

## The website

[`site/`](site/) is a static site: a ranking of about 2,000 companies (US large and mid caps, plus France, Japan, Korea, China, Hong Kong, South Africa and foreign issuers listed in the US), an earnings calendar and one page per stock (price vs sector ETF and S&P 500, the bot's 0-10 score and what drives it, the analysts' consensus and price targets, the move priced by options before the next release, the last 12 quarters, peers, and the one-page note). The bot's score ranks the release's predicted 2-day reaction against every release since 2015; out of sample, releases scored 8-10 were followed by about +1.3% on average over two days, releases scored 0-2 by about -1.2%.

A GitHub Action ([`.github/workflows/site.yml`](.github/workflows/site.yml)) refreshes the data every weekday, keeping the panel and the site's data on the `data-state` branch (one commit, rewritten each run) (`demo/update_panel.py`, `site_market.py`, `site_notes.py`, `site_build.py`) and publishes it with GitHub Pages.

## Put the app online for free

1. On [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, click *Create app*, pick this repository, branch `main`, file `app.py`.
2. In *Advanced settings → Secrets*, paste `EA_SEC_USER_AGENT = "Your Name your@email"` (the SEC requires it). Add `ANTHROPIC_API_KEY = "..."` only if you want the AI extraction; without it the app runs in free mode (XBRL figures and ratios, dictionary tone, rule-based guidance).
3. Deploy. Anyone with the link can type a ticker and get the note.

## Limits, stated plainly

- The full panel was built with [`.github/workflows/build-panel.yml`](.github/workflows/build-panel.yml): 10 parallel runners, about 30 minutes per universe.
- Survivorship: `--universe file.csv` accepts CIKs so delisted firms are included, but Yahoo prices for delisted tickers are often missing; those events drop out and the count is reported.
- Tickers are mapped to the *current* SEC CIK. A company that moved under a new holding company (Exxon Mobil in 2026) only has its recent releases under the new CIK: give the old CIK in `--universe`.
- XBRL Q4 EPS is derived (FY minus Q1–Q3) and approximate; Q4 figures are flagged "derived" in the checks.
- Free data has no consensus estimates, so the surprise is the seasonal random-walk SUE, not surprise vs analysts.
- This is a research tool, not a trading bot and not investment advice.
