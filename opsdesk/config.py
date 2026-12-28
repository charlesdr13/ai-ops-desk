"""Settings read from the environment on every access, so tests can change env freely."""
import os

_DEFAULTS = {
    "OPSDESK_DB": "opsdesk.db",
    "LLM_PROVIDER": "mock",  # mock | openrouter | opengateway | anthropic
    "OPENROUTER_API_KEY": "",
    "OPENROUTER_MODEL": "openai/gpt-4o-mini",
    "OPENGATEWAY_API_KEY": "",
    "OPENGATEWAY_MODEL": "deepseek/deepseek-v4.1-flash-ultrafast",
    "ANTHROPIC_API_KEY": "",
    "ANTHROPIC_MODEL": "claude-haiku-5-5",
    "LLM_DAILY_CALL_CAP": 500,
    "LLM_DAILY_USD_CAP": 0.50,
    "SMTP_HOST": "",
    "SMTP_PORT": 587,
    "SMTP_USER": "",
    "SMTP_PASSWORD": "",
    "SMTP_FROM": "",
    "TELEGRAM_BOT_TOKEN": "",
    "TELEGRAM_CHAT_ID": "",
    "PUBLIC_DEMO": False,
    "PROXY_SECRET": "",  # set when a front proxy (e.g. a Cloudflare Worker) passes the visitor's IP in X-Visitor-IP
    "REPORT_EMAIL_TO": "ops@example.com",
}


def load_env(path: str = ".env") -> None:
    """KEY=VALUE lines from a .env file; variables already in the environment win."""
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return
    for line in lines:
        key, sep, val = line.partition("=")
        if sep and not key.lstrip().startswith("#") and key.strip():
            os.environ.setdefault(key.strip(), val.strip().strip("\"'"))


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
