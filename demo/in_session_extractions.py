"""Run verification and notes on extractions that Claude wrote by hand in a chat session
(no API call, no cost). Each file in the folder is one Extraction, named TICKER.json, for
that company's latest earnings release.

    python demo/in_session_extractions.py docs/in_session/extractions results/in_session
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from earnings_agent import analyst, note, verify
from earnings_agent.extract import Extraction, Extractor

MODEL = "claude-opus-5-5, in a chat session (no API)"


class FromFile:
    """Stands in for the API client: returns the hand-written extraction."""
    def __init__(self, ex):
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=lambda **kw: SimpleNamespace(stop_reason="end_turn", parsed_output=ex)))


src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
rows, summary = [], []
for f in sorted(src.glob("*.json")):
    ex = Extraction.model_validate_json(f.read_text())
    r = analyst.analyse(f.stem, extractor=Extractor(model=MODEL, client=FromFile(ex)), previous_guidance=False)
    note.write(r, out)
    (out / f"{f.stem}.json").write_text(analyst.to_json(r))
    s = verify.summary(r.checks)
    summary.append({"ticker": r.ticker, "company": r.company, "release": r.filed.strftime("%Y-%m-%d"), **s,
                    "credit_alerts": len(r.credit.alerts) if r.credit else 0, "release_url": r.release_url})
    for c in r.checks:
        rows.append({"ticker": r.ticker, "accession": r.release_url.split("/")[-2], "release_url": r.release_url, **c.as_dict(), "human_ok": ""})
pd.DataFrame(rows).to_csv(out / "audit.csv", index=False)
sm = pd.DataFrame(summary)
sm.to_csv(out / "summary.csv", index=False)
print(sm.drop(columns=["release_url"]).to_string(index=False))
print(json.dumps({k: int(sm[k].sum()) for k in ["figures", "figures_checked_vs_xbrl", "figures_verified", "figures_mismatch", "items_quote_not_found", "items"]}))
