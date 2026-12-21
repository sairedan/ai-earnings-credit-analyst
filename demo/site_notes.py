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
T = sorted(pd.read_csv("data/events.csv").ticker.unique())
old = {r["ticker"]: r for r in json.loads(OUT.read_text())} if OUT.exists() else {}


def one(t):
    try:
        r = analyst.analyse(t, use_llm=False)
        cm = r.credit
        (SITE / "notes" / f"{t}.html").write_text(note.render(r))
        return dict(ticker=t, company=r.company, release=f"{r.filed:%Y-%m-%d}", figures=r.xbrl_figures,
                    credit={k: (str(v) if hasattr(v, "isoformat") else v) for k, v in cm.as_dict().items()} if cm else None,
                    credit_alerts=cm.alerts if cm else [], ai=t in AI)
    except Exception as e:  # keep yesterday's note rather than drop the company
        print(t, "ERR", e, file=sys.stderr)
        return old.get(t)


with ThreadPoolExecutor(4) as ex:
    rows = [r for r in ex.map(one, T) if r]
OUT.write_text(json.dumps(rows, default=str))
print(len(rows), "notes")
