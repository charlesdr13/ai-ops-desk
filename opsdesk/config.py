"""Settings read from the environment on every access, so tests can change env freely."""
import os

_DEFAULTS = {
    "OPSDESK_DB": "opsdesk.db",
    "LLM_PROVIDER": "mock",  # mock | openrouter
    "OPENROUTER_API_KEY": "",
    "OPENROUTER_MODEL": "openai/gpt-4o-mini",
    "LLM_DAILY_CALL_CAP": 500,
    "SMTP_HOST": "",
    "SMTP_PORT": 587,
    "SMTP_USER": "",
    "SMTP_PASSWORD": "",
    "SMTP_FROM": "",
    "TELEGRAM_BOT_TOKEN": "",
    "TELEGRAM_CHAT_ID": "",
    "PUBLIC_DEMO": False,
}


class Settings:
    def __getattr__(self, name: str):
        if name not in _DEFAULTS:
            raise AttributeError(name)
        default = _DEFAULTS[name]
        raw = os.environ.get(name)
        if raw is None:
            return default
        if isinstance(default, bool):
            return raw.strip().lower() in ("1", "true", "yes", "on")
        return type(default)(raw)


settings = Settings()
