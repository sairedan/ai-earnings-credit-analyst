"""Repair: refills Yahoo data lost in one update from the pages published just before it.

    python demo/restore_pages.py OLD_PAGES_DIR site_data/raw
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from yahoo_keep import keep  # noqa: E402

OLD, RAW = Path(sys.argv[1]), Path(sys.argv[2])
n = 0
for f in RAW.glob("*.json"):
    page = OLD / f.name
    if f.name.startswith("_") or not page.exists():
        continue
    d, p = json.loads(f.read_text()), json.loads(page.read_text())
    if d.get("kind") == "world":
        continue
    nx = {k: v for k, v in (p.get("next") or {}).items() if k not in ("implied", "hist_abs_move_pct", "daily_vol_pct")}
    before = json.dumps(d, sort_keys=True, default=str)
    d = keep(d, {"analysts": p.get("analysts"), "surprises": p.get("surprises"), "next": nx}, ("analysts", "surprises", "next"))
    if json.dumps(d, sort_keys=True, default=str) != before:
        f.write_text(json.dumps(d, default=str))
        n += 1
print(n, "companies restored")
