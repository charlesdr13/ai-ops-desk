"""Follow-up sequences over email/SMS. tick() enrolls matching quotes, stops finished
contacts, and sends due steps through outbox.send (once each)."""
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from opsdesk import llm, outbox, tools, visitor
from opsdesk.config import settings
from opsdesk.db import connect

NAV = {"title": "Follow-ups", "page": "followups.html"}
RULE = "quote_unaccepted"  # trigger of the ready rule
RULE_DAYS = 7

SCHEMA = """
CREATE TABLE IF NOT EXISTS fu_sequences (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, trigger TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS fu_steps (
    id INTEGER PRIMARY KEY, sequence_id INTEGER NOT NULL REFERENCES fu_sequences(id),
    day_offset INTEGER NOT NULL, channel TEXT NOT NULL,  -- email | sms
    subject TEXT NOT NULL DEFAULT '', template TEXT NOT NULL, personalize INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS fu_enrollments (
    id INTEGER PRIMARY KEY, sequence_id INTEGER NOT NULL REFERENCES fu_sequences(id),
    name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
    trigger_ref TEXT NOT NULL, enrolled_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',  -- active | done | converted | stopped
    stop_reason TEXT NOT NULL DEFAULT '', owner TEXT, UNIQUE (sequence_id, trigger_ref));
CREATE TABLE IF NOT EXISTS fu_sent (
    enrollment_id INTEGER NOT NULL, step_id INTEGER NOT NULL, outbox_id INTEGER, sent_at TEXT NOT NULL,
    PRIMARY KEY (enrollment_id, step_id));
CREATE TABLE IF NOT EXISTS quotes (
    ref TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '',
    amount REAL NOT NULL DEFAULT 0, status TEXT NOT NULL,  -- sent | viewed | accepted | declined
    viewed_at TEXT, updated_at TEXT NOT NULL, owner TEXT);
"""
OWNED = ("fu_enrollments", "quotes")

router = APIRouter()


def clock() -> datetime:
    """The module's 'now'. Tests monkeypatch this."""
    return datetime.now(UTC)


def _ts(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")  # same format as db.now()


def _parse(s: str) -> datetime:
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class _Fields(dict):
    def __missing__(self, key):
        return "{" + key + "}"


def _render(text: str, e) -> str:
    return text.format_map(_Fields(name=e["name"], email=e["email"]))


def _enroll(conn, sequence_id, name, email, phone, trigger_ref, owner=None) -> int:
    conn.execute(
        "INSERT OR IGNORE INTO fu_enrollments (sequence_id, name, email, phone, trigger_ref, enrolled_at, owner)"
        " VALUES (?,?,?,?,?,?,?)",
        (sequence_id, name, email, phone, trigger_ref, _ts(clock()), owner),
    )
    return conn.execute(
        "SELECT id FROM fu_enrollments WHERE sequence_id=? AND trigger_ref=?", (sequence_id, trigger_ref)
    ).fetchone()["id"]


def _suppression_exists(conn) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='suppression'").fetchone())


def _stop_finished(conn):
    for status, quote_status, why in (("converted", "accepted", "quote accepted"), ("stopped", "declined", "quote declined")):
        conn.execute(
            "UPDATE fu_enrollments SET status=?, stop_reason=? WHERE status='active' AND trigger_ref IN"
            " (SELECT 'quote:' || ref FROM quotes WHERE status=?)",
            (status, why, quote_status),
        )
    if _suppression_exists(conn):  # owned by the replies module; read only
        conn.execute(
            "UPDATE fu_enrollments SET status='stopped', stop_reason='suppressed' WHERE status='active'"
            " AND lower(email) IN (SELECT lower(email) FROM suppression)"
        )


def _enroll_rule(conn):
    seq = conn.execute("SELECT id FROM fu_sequences WHERE trigger=? ORDER BY id LIMIT 1", (RULE,)).fetchone()
    if not seq:
        return
    cutoff = clock() - timedelta(days=RULE_DAYS)
    for q in conn.execute("SELECT * FROM quotes WHERE status='viewed' AND viewed_at IS NOT NULL"):
        if _parse(q["viewed_at"]) <= cutoff:
            _enroll(conn, seq["id"], q["name"], q["email"], q["phone"], f"quote:{q['ref']}", q["owner"])


def _body(step, e) -> str:
    text = _render(step["template"], e)
    if not step["personalize"]:
        return text
    try:
        return llm.complete_text(
            "Rewrite this follow-up message warmly in the same length. Keep every fact. Return only the message.",
            text, lambda: text, "followups.personalize",
        )
    except llm.LLMError:
        return text  # optional step: a capped or failing LLM must not block the send


def _due_steps(conn, now: datetime):
    for e in conn.execute("SELECT * FROM fu_enrollments WHERE status='active' ORDER BY id").fetchall():
        for s in conn.execute(
            "SELECT * FROM fu_steps WHERE sequence_id=? AND id NOT IN"
            " (SELECT step_id FROM fu_sent WHERE enrollment_id=?) ORDER BY day_offset, id",
            (e["sequence_id"], e["id"]),
        ).fetchall():
            if _parse(e["enrolled_at"]) + timedelta(days=s["day_offset"]) <= now:
                yield e, s


def tick() -> None:
    conn = connect()
    now = clock()
    _stop_finished(conn)
    _enroll_rule(conn)
    _stop_finished(conn)  # a quote already accepted never gets a first message
    for e, s in list(_due_steps(conn, now)):
        # claim first: a second tick sees the row and skips, so a step is never sent twice
        if not conn.execute(
            "INSERT OR IGNORE INTO fu_sent (enrollment_id, step_id, sent_at) VALUES (?,?,?)", (e["id"], s["id"], _ts(now))
        ).rowcount:
            continue
        to = e["phone"] if s["channel"] == "sms" else e["email"]
        if to:  # no address for this channel: the step is skipped, not retried forever
            oid = outbox.send(s["channel"], to, _render(s["subject"], e), _body(s, e), ref=f"followups:{e['id']}:{s['id']}")
            conn.execute("UPDATE fu_sent SET outbox_id=? WHERE enrollment_id=? AND step_id=?", (oid, e["id"], s["id"]))
    conn.execute(
        "UPDATE fu_enrollments SET status='done' WHERE status='active' AND NOT EXISTS ("
        " SELECT 1 FROM fu_steps s WHERE s.sequence_id=fu_enrollments.sequence_id AND NOT EXISTS ("
        "  SELECT 1 FROM fu_sent x WHERE x.enrollment_id=fu_enrollments.id AND x.step_id=s.id))"
    )


def seed(conn) -> None:
    conn.execute("INSERT OR IGNORE INTO fu_sequences (name, trigger) VALUES ('Unaccepted quote', ?)", (RULE,))
    sid = conn.execute("SELECT id FROM fu_sequences WHERE name='Unaccepted quote'").fetchone()["id"]
    if not conn.execute("SELECT 1 FROM fu_steps WHERE sequence_id=?", (sid,)).fetchone():
        for day, ch, subj, text in (
            (0, "email", "Your quote from Harbor Lane Cleaning", "Hi {name}, you looked at our quote last week. Any questions I can answer?"),
            (3, "sms", "", "Hi {name}, Harbor Lane Cleaning here. Happy to adjust the quote. Reply any time."),
            (7, "email", "Last note about your quote", "Hi {name}, I'll close your quote this week unless you'd like to go ahead."),
        ):
            conn.execute(
                "INSERT INTO fu_steps (sequence_id, day_offset, channel, subject, template, personalize) VALUES (?,?,?,?,?,?)",
                (sid, day, ch, subj, text, int(day == 7)),
            )
    now = clock()
    for ref, name, status, viewed_days in (
        ("Q-1001", "Maren Oyelaran", "viewed", 10),
        ("Q-1002", "Tobias Wren", "viewed", 8),
        ("Q-1003", "Priya Delacroix-Hunt", "viewed", 3),
        ("Q-1004", "Colm Ashgrove", "sent", None),
        ("Q-1005", "Ines Valderrama", "accepted", 12),
        ("Q-1006", "Odalys Finch", "declined", 9),
    ):
        first = name.split()[0].lower()
        conn.execute(
            "INSERT OR IGNORE INTO quotes (ref, name, email, phone, amount, status, viewed_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
            (ref, name, f"{first}@example.test", f"+1555010{ref[-2:]}", 400 + 25 * int(ref[-1]), status,
             _ts(now - timedelta(days=viewed_days)) if viewed_days is not None else None, _ts(now)),
        )


# --- API ---

class Quote(BaseModel):
    ref: str
    name: str
    email: str = ""
    phone: str = ""
    amount: float = 0
    status: Literal["sent", "viewed", "accepted", "declined"]
    viewed_at: str | None = None


@router.post("/quotes")
def upsert_quote(q: Quote, request: Request):
    conn = connect()
    viewed = q.viewed_at
    if q.status in ("viewed", "accepted", "declined") and not viewed:
        viewed = _ts(clock())
    if viewed:
        try:
            _parse(viewed)
        except ValueError:
            raise HTTPException(422, "viewed_at must be ISO-8601") from None
    cur = conn.execute(
        "INSERT INTO quotes (ref, name, email, phone, amount, status, viewed_at, updated_at, owner) VALUES (?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(ref) DO UPDATE SET name=excluded.name, email=excluded.email, phone=excluded.phone,"
        " amount=excluded.amount, status=excluded.status, updated_at=excluded.updated_at,"
        " viewed_at=COALESCE(excluded.viewed_at, quotes.viewed_at)"
        " WHERE quotes.owner IS excluded.owner",  # only the visitor who made a quote (or anyone, off the demo) can change it
        (q.ref, q.name, q.email, q.phone, q.amount, q.status, viewed, _ts(clock()), visitor.of(request)),
    )
    if not cur.rowcount:
        raise HTTPException(409, f"quote {q.ref!r} already exists")
    return dict(conn.execute("SELECT * FROM quotes WHERE ref=?", (q.ref,)).fetchone())


@router.get("/quotes")
def list_quotes(request: Request):
    cond, args = visitor.where(request)
    return [dict(r) for r in connect().execute(f"SELECT * FROM quotes WHERE {cond} ORDER BY updated_at DESC, ref", args)]


@router.get("/sequences")
def list_sequences():
    conn = connect()
    return [
        {**dict(s), "steps": [dict(x) for x in conn.execute(
            "SELECT * FROM fu_steps WHERE sequence_id=? ORDER BY day_offset, id", (s["id"],))]}
        for s in conn.execute("SELECT * FROM fu_sequences ORDER BY id")
    ]


@router.get("/enrollments")
def list_enrollments(request: Request):
    conn = connect()
    out = []
    cond, args = visitor.where(request, "e.owner")
    for e in conn.execute(f"SELECT e.*, q.name AS sequence FROM fu_enrollments e JOIN fu_sequences q ON q.id=e.sequence_id WHERE {cond} ORDER BY e.id DESC", args):
        nxt = conn.execute(
            "SELECT day_offset, channel FROM fu_steps WHERE sequence_id=? AND id NOT IN"
            " (SELECT step_id FROM fu_sent WHERE enrollment_id=?) ORDER BY day_offset, id LIMIT 1",
            (e["sequence_id"], e["id"]),
        ).fetchone()
        due = _ts(_parse(e["enrolled_at"]) + timedelta(days=nxt["day_offset"])) if nxt and e["status"] == "active" else None
        out.append({**dict(e), "next_channel": nxt["channel"] if due else None, "next_due": due})
    return out


class Mark(BaseModel):
    status: Literal["converted", "stopped"]


@router.post("/enrollments/{enrollment_id}/status")
def mark_enrollment(enrollment_id: int, m: Mark, request: Request):
    cond, args = visitor.where(request)
    cur = connect().execute(
        f"UPDATE fu_enrollments SET status=?, stop_reason='marked manually' WHERE id=? AND status='active' AND {cond}",
        (m.status, enrollment_id, *args),
    )
    if not cur.rowcount:
        raise HTTPException(404, "no active enrollment with that id")
    return {"status": m.status}


# --- agent tool ---

class EnrollArgs(BaseModel):
    sequence: str
    name: str
    email: str = ""
    phone: str = ""
    trigger_ref: str = ""


def _undo_enroll(result: dict) -> None:
    connect().execute(
        "UPDATE fu_enrollments SET status='stopped', stop_reason='rolled back' WHERE id=?", (result["enrollment_id"],)
    )


@tools.tool("followups.enroll", "Enroll a contact in a follow-up sequence by sequence name", EnrollArgs, write=True, undo=_undo_enroll)
def enroll_tool(a: EnrollArgs) -> dict:
    conn = connect()
    seq = conn.execute("SELECT id FROM fu_sequences WHERE name=?", (a.sequence,)).fetchone()
    if not seq:
        raise tools.ToolError(f"no sequence {a.sequence!r}")
    ref = a.trigger_ref or f"manual:{a.email or a.phone or a.name}"
    owner = visitor.acting_owner(conn)
    if settings.PUBLIC_DEMO:  # agent refs get their own per-owner key, so none can take or probe a quote:<ref>
        ref = f"agent:{owner or ''}:{ref}"
    eid = _enroll(conn, seq["id"], a.name, a.email, a.phone, ref, owner)
    row = conn.execute("SELECT owner FROM fu_enrollments WHERE id=?", (eid,)).fetchone()
    if row["owner"] != owner:  # same sequence+ref already belongs to someone else; never hand out (or roll back) theirs
        raise tools.ToolError("already enrolled")
    return {"enrollment_id": eid}
