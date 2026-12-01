"""One inbox for cold email replies: AI classifies, drafts an answer, a human edits and approves."""
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from opsdesk import jobs, outbox, visitor
from opsdesk.db import connect, now
from opsdesk.llm import complete_json, complete_text
from opsdesk.tools import tool

NAV = {"title": "Replies", "page": "replies.html"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY, thread_id TEXT NOT NULL, campaign TEXT, from_addr TEXT NOT NULL, to_addr TEXT,
    subject TEXT, body TEXT, category TEXT, draft TEXT,
    status TEXT NOT NULL DEFAULT 'needs_answer',  -- needs_answer | snoozed | sent | handled | no_action
    snooze_until TEXT, received_at TEXT, sent_at TEXT, owner TEXT);
-- a visitor's own wording of a sample reply's draft; the sample row itself is never edited in the demo
CREATE TABLE IF NOT EXISTS reply_drafts (reply_id INTEGER NOT NULL, visitor TEXT NOT NULL, draft TEXT NOT NULL, PRIMARY KEY (reply_id, visitor));
CREATE TABLE IF NOT EXISTS suppression (email TEXT PRIMARY KEY, reason TEXT, created_at TEXT);
"""
Category = Literal["interested", "question", "not_now", "not_interested", "out_of_office", "unsubscribe", "bounce"]
DRAFTED = ("interested", "question", "not_now")
KEYWORDS = [  # first match wins; the mock classifier only
    ("bounce", ("undeliverable", "delivery failed", "mailer-daemon")),
    ("out_of_office", ("out of office", "auto-reply", "on leave")),
    ("unsubscribe", ("unsubscribe", "remove me", "stop emailing")),
    ("not_interested", ("not interested", "no thanks", "no thank")),
    ("not_now", ("not now", "next quarter", "later this year", "check back")),
    ("interested", ("interested", "book", "demo", "call", "sounds good")),
    ("question", ("?", "how ", "pricing", "price")),
]
OWNED = ("replies",)
router = APIRouter()


class Inbound(BaseModel):
    from_addr: str
    to_addr: str = ""
    subject: str = ""
    body: str
    thread_id: str
    campaign: str = ""


class Classification(BaseModel):
    category: Category


def _classify(reply: Inbound) -> str:
    text = f"{reply.subject} {reply.body}".lower()
    guess = next((c for c, words in KEYWORDS if any(w in text for w in words)), "question")
    return complete_json(
        "Classify this reply to a cold sales email.", f"Subject: {reply.subject}\n\n{reply.body}",
        Classification, lambda: {"category": guess}, "replies.classify",
    ).category


def _mock_draft(reply: Inbound, category: str) -> str:
    return {
        "interested": "Thanks for getting back to us. Happy to set up a short call: does Thursday or Friday suit you?",
        "question": "Good question. Short answer: we set it up for you and you pay per month, no contract. Want details on a call?",
        "not_now": "Understood, thanks for the honest answer. We will check back with you next quarter.",
    }[category]


def ingest(reply: Inbound, request: Request | None = None) -> dict:
    conn = connect()
    addr = reply.from_addr.strip().lower()
    category = _classify(reply)
    if category == "unsubscribe":
        suppress(addr, "unsubscribe")
    suppressed = bool(conn.execute("SELECT 1 FROM suppression WHERE email=?", (addr,)).fetchone())
    draft = ""
    if category in DRAFTED and not suppressed:
        draft = complete_text(
            "Write a short, friendly reply to this prospect. No promises about price or dates.",
            f"Category: {category}\nSubject: {reply.subject}\n\n{reply.body}",
            lambda: _mock_draft(reply, category), "replies.draft",
        )
    status = "needs_answer" if draft else "no_action"
    cur = conn.execute(
        "INSERT INTO replies (thread_id, campaign, from_addr, to_addr, subject, body, category, draft, status, received_at, owner)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (reply.thread_id, reply.campaign, addr, reply.to_addr, reply.subject, reply.body, category, draft, status, now(),
         visitor.of(request)),
    )
    return get(cur.lastrowid, request)


def suppress(email: str, reason: str) -> None:
    connect().execute(
        "INSERT OR IGNORE INTO suppression (email, reason, created_at) VALUES (?,?,?)", (email.lower(), reason, now())
    )


def _own_drafts(rows: list[dict], request) -> list[dict]:
    """Show this visitor their own wording on sample replies."""
    v = visitor.of(request)
    if v and rows:
        mine = dict(connect().execute("SELECT reply_id, draft FROM reply_drafts WHERE visitor=?", (v,)).fetchall())
        for r in rows:
            r["draft"] = mine.get(r["id"], r["draft"]) if r["owner"] is None else r["draft"]
    return rows


def get(reply_id: int, request=None) -> dict:
    row = connect().execute("SELECT * FROM replies WHERE id=?", (reply_id,)).fetchone()
    if row is None or not visitor.sees(request, row["owner"]):
        raise LookupError(f"no reply {reply_id}")
    return _own_drafts([dict(row)], request)[0]


def listing(category: str | None = None, status: str | None = None, request=None) -> list[dict]:
    cond, args = visitor.where(request)
    rows = connect().execute(
        "SELECT * FROM replies WHERE (?1 IS NULL OR category=?1) AND (?2 IS NULL OR status=?2) AND " + cond.replace("?", "?3") +
        " ORDER BY campaign, received_at DESC, id DESC", (category, status, *args),
    ).fetchall()
    return _own_drafts([dict(r) for r in rows], request)


def send_reply(reply_id: int, request=None) -> dict:
    """The one send path: refuses suppressed addresses, goes through the outbox."""
    r = get(reply_id, request)
    if connect().execute("SELECT 1 FROM suppression WHERE email=?", (r["from_addr"],)).fetchone():
        raise ValueError(f"{r['from_addr']} is suppressed")
    if r["status"] == "sent":
        raise ValueError("already sent")
    if not r["draft"].strip():
        raise ValueError("no draft to send")
    subject = r["subject"] if r["subject"].lower().startswith("re:") else f"Re: {r['subject']}"
    conn = connect()
    if not conn.execute("UPDATE replies SET status='sending' WHERE id=? AND status NOT IN ('sent','sending')",
                        (reply_id,)).rowcount:  # a concurrent click loses here
        raise ValueError("already sent")
    try:
        outbox_id = outbox.send("email", r["from_addr"], subject, r["draft"], ref=f"reply:{reply_id}")
        failed = conn.execute("SELECT error FROM outbox WHERE id=? AND status='error'", (outbox_id,)).fetchone()
        if failed:  # outbox records delivery errors instead of raising
            raise RuntimeError(f"send failed: {failed[0]}")
    except Exception:
        conn.execute("UPDATE replies SET status=? WHERE id=?", (r["status"], reply_id))
        raise
    conn.execute("UPDATE replies SET status='sent', sent_at=? WHERE id=?", (now(), reply_id))
    return {"reply_id": reply_id, "outbox_id": outbox_id}


def snooze(reply_id: int, until: str, request=None) -> dict:
    """until: ISO date or datetime (a bare date means 09:00 UTC)."""
    when = datetime.fromisoformat(until)
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC, hour=9) if len(until) <= 10 else when.replace(tzinfo=UTC)
    run_at = when.astimezone(UTC).isoformat(timespec="seconds")
    r = get(reply_id, request)
    connect().execute("UPDATE replies SET status='snoozed', snooze_until=? WHERE id=?", (run_at, reply_id))
    jobs.enqueue("replies.snooze_due", {"reply_id": reply_id, "thread_id": r["thread_id"]}, run_at=run_at)
    return get(reply_id, request)


@jobs.handler("replies.snooze_due")
def snooze_due(payload: dict) -> None:
    conn = connect()
    cur = conn.execute(  # only if still snoozed: a send or handled in between wins
        "UPDATE replies SET status='needs_answer', snooze_until=NULL WHERE id=? AND status='snoozed'",
        (payload["reply_id"],),
    )
    if cur.rowcount:
        outbox.send("telegram", "", "Reply reminder", f"Thread {payload['thread_id']} needs an answer again.",
                    ref=f"reply:{payload['reply_id']}")


# --- tools ---

class ListParams(BaseModel):
    category: Category | None = None
    status: str | None = None


class SendParams(BaseModel):
    reply_id: int


@tool("replies.list", "List cold-email replies, optionally by category or status", ListParams)
def _list_tool(a: ListParams) -> dict:
    return {"replies": listing(a.category, a.status)}


@tool("replies.send_draft", "Send the saved draft answer for a reply by email", SendParams, write=True)
def _send_tool(a: SendParams) -> dict:
    return send_reply(a.reply_id)


# --- api ---

def _guard(fn, *args):
    try:
        return fn(*args)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


class DraftBody(BaseModel):
    draft: str


class SnoozeBody(BaseModel):
    until: str


@router.post("/inbound")
def inbound(reply: Inbound, request: Request):
    return ingest(reply, request)


@router.get("/list")
def list_replies(request: Request, category: str | None = None, status: str | None = None):
    return listing(category, status, request)


@router.put("/{reply_id}/draft")
def save_draft(reply_id: int, b: DraftBody, request: Request):
    row = _guard(get, reply_id, request)
    v = visitor.of(request)
    if v and row["owner"] is None:  # a sample: keep this visitor's wording apart from everyone else's
        connect().execute("INSERT OR REPLACE INTO reply_drafts (reply_id, visitor, draft) VALUES (?,?,?)", (reply_id, v, b.draft))
    else:
        connect().execute("UPDATE replies SET draft=? WHERE id=?", (b.draft, reply_id))
    return get(reply_id, request)


@router.post("/{reply_id}/send")  # a human clicked the button, so no approval step
def send(reply_id: int, request: Request):
    return _guard(send_reply, reply_id, request)


@router.post("/{reply_id}/snooze")
def snooze_reply(reply_id: int, b: SnoozeBody, request: Request):
    return _guard(snooze, reply_id, b.until, request)


@router.post("/{reply_id}/handled")
def handled(reply_id: int, request: Request):
    _guard(get, reply_id, request)
    connect().execute("UPDATE replies SET status='handled' WHERE id=?", (reply_id,))
    return get(reply_id, request)


def seed(conn) -> None:
    if conn.execute("SELECT 1 FROM replies").fetchone():
        return
    samples = [
        ("Harbor Dental outreach", "maria@brightsmile.example", "Re: Fewer no-shows", "Sounds good, can we book a demo this week?"),
        ("Harbor Dental outreach", "ken@northpark-ortho.example", "Re: Fewer no-shows", "How does pricing work? Is there a contract?"),
        ("Harbor Dental outreach", "office@lakeview-dental.example", "Re: Fewer no-shows", "Not now, check back next quarter."),
        ("Harbor Dental outreach", "dr.osei@cedarfamily.example", "Re: Fewer no-shows", "Not interested, no thanks."),
        ("Pine Roofing leads", "tom@ridgeline-roofs.example", "Re: Storm season", "Out of office until the 14th, auto-reply."),
        ("Pine Roofing leads", "sam@stonebridge-build.example", "Re: Storm season", "Please unsubscribe me from this list."),
        ("Pine Roofing leads", "mailer-daemon@oldmail.example", "Undeliverable: Storm season", "Delivery failed: mailbox not found."),
        ("Pine Roofing leads", "lena@copperhill-roofing.example", "Re: Storm season", "Interested. Can you call me Tuesday?"),
        ("Fable Yoga studios", "amy@sunrise-flow.example", "Re: Class waitlists", "What integrations do you support?"),
        ("Fable Yoga studios", "raj@urbanasana.example", "Re: Class waitlists", "Not now, maybe later this year."),
        ("Fable Yoga studios", "jo@quietmat.example", "Re: Class waitlists", "Remove me, stop emailing."),
        ("Fable Yoga studios", "pia@lotus-loft.example", "Re: Class waitlists", "Sounds good, send times for a call."),
    ]
    for i, (campaign, who, subject, body) in enumerate(samples):
        r = Inbound(from_addr=who, to_addr="hello@demo-outreach.example", subject=subject, body=body,
                    thread_id=f"th-{i + 1:03d}", campaign=campaign)
        ingest(r)
