"""Website notes: the free one-page note for each company's latest release, plus the hand-run
AI notes from docs/in_session. Writes SITE/notes/*.html and a JSON summary for site_build.py.

    python demo/site_notes.py SITE_DIR NOTES_JSON
"""
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from earnings_agent import analyst, note

SITE, OUT = Path(sys.argv[1]), Path(sys.argv[2])
(SITE / "notes").mkdir(parents=True, exist_ok=True)
AI = {}
for p in Path("docs/in_session").glob("note_*.html"):
    t = p.name.split("_")[1]
    AI[t] = p
    shutil.copy(p, SITE / "notes" / f"{t}_ia.html")
sys.path.insert(0, str(Path(__file__).parent))
from site_common import site_universe  # noqa: E402

U = site_universe(pd.read_csv("data/events.csv", usecols=["ticker", "cik", "accession", "filed"]))
ACC = dict(zip(U.ticker, U.accession))
old = {r["ticker"]: r for r in json.loads(OUT.read_text())} if OUT.exists() else {}
# A note is rewritten when the company has published a new release since the last run, or when
# the reading rules changed (RULE_VERSION), so every page shows the current reading.
RULE_VERSION = 8
def waiting(r):
    """Written before the accounts were filed: figures missing, read again until they are there."""
    end = str((r.get("credit") or {}).get("period_end") or "")[:10]
    return not r.get("figures") or (end and (pd.Timestamp(r["release"]) - pd.Timestamp(end)).days > 125)


T = [t for t in U.ticker if waiting(old.get(t, {})) or old.get(t, {}).get("accession") != ACC[t] or old.get(t, {}).get("rule_version") != RULE_VERSION
     or not (SITE / "notes" / f"{t}.html").exists()]
print(len(U), "companies,", len(T), "notes to write")


def one(t):
    try:
        r = analyst.analyse(t, ACC[t], use_llm=False)
        cm = r.credit
        (SITE / "notes" / f"{t}.html").write_text(note.render(r))
        return dict(ticker=t, accession=ACC[t], company=r.company, release=f"{r.filed:%Y-%m-%d}", figures=r.xbrl_figures,
                    credit={k: (str(v) if hasattr(v, "isoformat") else v) for k, v in cm.as_dict().items()} if cm else None,
                    credit_alerts=cm.alerts if cm else [], credit_status=r.credit_status, ai=t in AI,
                    guidance=r.guidance_rule, guidance_status=r.guidance_status, guidance_evidence=r.guidance_evidence, rule_version=RULE_VERSION)
    except Exception as e:  # keep yesterday's note rather than drop the company
        print(t, "ERR", e, file=sys.stderr)
        return old.get(t)


with ThreadPoolExecutor(4) as ex:
    fresh = {r["ticker"]: r for r in ex.map(one, T) if r}
rows = [fresh.get(t) or old.get(t) for t in U.ticker]
rows = [r for r in rows if r]
OUT.write_text(json.dumps(rows, default=str))
print(len(rows), "notes,", len(fresh), "new")
