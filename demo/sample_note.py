"""Write a sample note from the offline test fixtures: fictional company ACME, no network,
no API call. Shows what `earnings-agent note TICKER` produces."""
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import test_analyst as fx  # noqa: E402
from earnings_agent import analyst, config, note  # noqa: E402
from earnings_agent.extract import Extractor  # noqa: E402

mp = pytest.MonkeyPatch()
fx.install_fake_edgar(mp)
mp.setattr(config, "CACHE_DIR", Path(tempfile.mkdtemp()))
r = analyst.analyse("ACME", extractor=Extractor(model="stub (sample)", client=fx.StubClient(fx.good_extraction())))
out = note.write(r, ROOT / "docs")
print(out)
