"""Daily digest across every module's tables, with a short AI summary, sent through the outbox."""
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, HTTPException

from opsdesk import outbox
from opsdesk.config import settings
from opsdesk.db import connect, now
from opsdesk.llm import LLMError, complete_text

NAV = {"title": "Reports", "page": "reports.html"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY, day TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT);
"""
router = APIRouter()

SUMMARY_SYSTEM = ("You write a two-sentence summary of an operations digest for a busy small-business owner."
                  " Use plain words: say \"AI calls\", never \"LLM\", and no other technical terms.")
MOCK_SUMMARY = "Quiet day: nothing needs urgent attention."


def _has(conn, table, *cols):
    """True when the table exists and has every column (other modules own these tables)."""
    have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}  # table is a literal below
    return bool(have) and set(cols) <= have


def _counts(conn, table, col, where="1", args=()):
    return [(r[0], r[1]) for r in conn.execute(
        f"SELECT {col}, COUNT(*) FROM {table} WHERE {where} GROUP BY {col} ORDER BY {col}", args)]


def _tickets(conn, day):
    if _has(conn, "tickets", "status"):
        return [f"- {s}: {n}" for s, n in _counts(conn, "tickets", "status")] or ["- none"]


def _replies(conn, day):
    if _has(conn, "replies", "category", "status"):
        lines = [f"- {c}: {n}" for c, n in _counts(conn, "replies", "category")] or ["- none"]
        n = conn.execute(f"SELECT COUNT(*) FROM replies WHERE status='needs_answer'").fetchone()[0]
        return lines + [f"- still need an answer: {n}"]


def _enrich(conn, day):
    if _has(conn, "enrich_rows", "status"):
        c = dict(_counts(conn, "enrich_rows", "status"))
        return [f"- done: {c.get('done', 0)}", f"- failed: {c.get('failed', 0)}"]


def _followups(conn, day):
    if _has(conn, "fu_sent"):
        return [f"- sent: {conn.execute('SELECT COUNT(*) FROM fu_sent').fetchone()[0]}"]


def _approvals(conn, day):
    n = conn.execute("SELECT COUNT(*) FROM pending_actions WHERE status='pending'").fetchone()[0]
    return [f"- waiting for approval: {n}"]


def _llm(conn, day):
    n, bad = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(ok=0), 0) FROM llm_calls WHERE created_at LIKE ?", (day + "%",)).fetchone()
    return [f"- calls: {n}", f"- errors: {bad}"]


SECTIONS = [("Tickets", _tickets), ("Replies", _replies), ("Lead research", _enrich),
            ("Follow-ups", _followups), ("Approvals", _approvals), ("AI calls", _llm)]


def digest(conn, day: str) -> str:
    parts = []
    for title, fn in SECTIONS:
        lines = fn(conn, day)
        if lines is not None:  # None = that module's table is not there
            parts.append(f"## {title}\n" + "\n".join(lines))
    facts = "\n\n".join(parts)
    try:
        summary = complete_text(SUMMARY_SYSTEM, facts, lambda: MOCK_SUMMARY, "reports.summary")
    except LLMError:
        summary = "Summary unavailable."
    return f"# Daily digest {day}\n\n{summary}\n\n{facts}\n"


def build(day: str) -> int:
    conn = connect()
    body = digest(conn, day)
    rid = conn.execute("INSERT INTO reports (day, body, created_at) VALUES (?,?,?)", (day, body, now())).lastrowid
    subject = f"Daily digest {day}"
    outbox.send("email", settings.REPORT_EMAIL_TO, subject, body, ref=f"report:{rid}")
    outbox.send("telegram", "", subject, body, ref=f"report:{rid}")
    return rid


def _report_day(today: str | None = None) -> str:
    # the previous full UTC day, so all of that day's LLM calls and errors are in the report
    return ((date.fromisoformat(today) if today else datetime.now(UTC).date()) - timedelta(days=1)).isoformat()


def tick(today: str | None = None) -> None:
    day = _report_day(today)
    if not connect().execute("SELECT 1 FROM reports WHERE day=?", (day,)).fetchone():
        build(day)


@router.get("")
def list_reports():
    return [dict(r) for r in connect().execute("SELECT id, day, created_at FROM reports ORDER BY id DESC")]


@router.post("/run")
def run():
    return {"id": build(_report_day())}  # same full day as tick, so a manual run never blocks it


@router.get("/{rid}")
def get_report(rid: int):
    r = connect().execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
    if not r:
        raise HTTPException(404, "no such report")
    return dict(r)
