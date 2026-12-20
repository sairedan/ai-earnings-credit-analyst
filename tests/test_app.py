"""The Streamlit app renders a note end to end (fake EDGAR, no LLM)."""
from streamlit.testing.v1 import AppTest


def test_app_renders(monkeypatch, tmp_path):
    import test_analyst as fx
    from earnings_agent import config

    fx.install_fake_edgar(monkeypatch)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "SEC_USER_AGENT", "test test@example.com")
    at = AppTest.from_file("../app.py", default_timeout=60).run()
    at.text_input[0].set_value("ACME").run()
    assert at.toggle[0].value is False  # no API key in tests: the free mode is the default
    at.button[0].click().run()
    assert not at.exception
    assert any("Figures read from XBRL" in m.label for m in at.metric)
