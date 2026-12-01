import sqlite3
from datetime import UTC, datetime

from opsdesk.config import settings

CORE_SCHEMA = """
CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY, purpose TEXT, provider TEXT, model TEXT,
    tokens_in INTEGER, tokens_out INTEGER, ok INTEGER, error TEXT, created_at TEXT,
    latency_ms INTEGER, cost_usd REAL, ref TEXT);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued | running | done | failed
    run_at TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3, error TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS pending_actions (
    id INTEGER PRIMARY KEY, tool TEXT NOT NULL, args TEXT NOT NULL, actor TEXT,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | running | approved | rejected | failed | rolled_back
    result TEXT, error TEXT, decided_by TEXT, reason TEXT, created_at TEXT, decided_at TEXT, ref TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY, action_id INTEGER, event TEXT, actor TEXT, detail TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY, channel TEXT, to_addr TEXT, subject TEXT, body TEXT, ref TEXT,
    status TEXT,  -- logged | sent | error
    error TEXT, created_at TEXT);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    # autocommit: every statement is its own transaction, so no handler can leave a lock open
    conn = sqlite3.connect(settings.OPSDESK_DB, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def migrate() -> None:
    from opsdesk.registry import load_modules  # lazy: modules import this file

    conn = connect()
    conn.executescript(CORE_SCHEMA)
    have = {r["name"] for r in conn.execute("PRAGMA table_info(llm_calls)")}
    for col, kind in (("latency_ms", "INTEGER"), ("cost_usd", "REAL"), ("ref", "TEXT")):
        if col not in have:  # databases made before these columns existed
            conn.execute(f"ALTER TABLE llm_calls ADD COLUMN {col} {kind}")
    if "ref" not in {r["name"] for r in conn.execute("PRAGMA table_info(pending_actions)")}:
        conn.execute("ALTER TABLE pending_actions ADD COLUMN ref TEXT")  # what raised the action, e.g. ticket:12
    for _, mod in load_modules():
        conn.executescript(getattr(mod, "SCHEMA", "") or "")
        for t in getattr(mod, "OWNED", ()):  # tables holding visitor-entered rows; databases made before `owner` existed
            if "owner" not in {r["name"] for r in conn.execute(f"PRAGMA table_info({t})")}:
                conn.execute(f"ALTER TABLE {t} ADD COLUMN owner TEXT")
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(tickets)")}
    if cols and "owner" not in cols:  # no tickets table when the desk module is not loaded
        conn.execute("ALTER TABLE tickets ADD COLUMN owner TEXT")  # visitor id in the public demo; NULL otherwise
    conn.close()
