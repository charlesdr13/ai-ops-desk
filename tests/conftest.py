import pytest

from opsdesk import db


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    """Fresh DB per test, mock LLM, no channel config."""
    monkeypatch.setenv("OPSDESK_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("LLM_PROVIDER", "mock")
    for k in ("SMTP_HOST", "TELEGRAM_BOT_TOKEN", "LLM_DAILY_CALL_CAP"):
        monkeypatch.delenv(k, raising=False)
    db.migrate()
