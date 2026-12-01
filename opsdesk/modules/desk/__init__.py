"""Ops desk: a router picks an agent per request, the agent works through tools, writes wait for approval."""
import json
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException
from fastapi import Request as HTTPRequest
from pydantic import BaseModel, Field

from opsdesk import jobs, llm, outbox, tools
from opsdesk.config import settings
from opsdesk.db import connect, now

NAV = {"title": "Desk", "page": "desk.html"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY, text TEXT NOT NULL, source TEXT, title TEXT, agent TEXT, priority TEXT,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued | working | waiting_approval | done | failed
    answer TEXT, error TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS ticket_events (
    id INTEGER PRIMARY KEY, ticket_id INTEGER NOT NULL, kind TEXT, detail TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS desk_notes (
    id INTEGER PRIMARY KEY, ticket_id INTEGER, text TEXT NOT NULL, created_at TEXT);
"""
MAX_STEPS = 4
CHECK_S = 3  # seconds between approval checks while someone is likely watching
SLOW_CHECK_S, FAST_CHECKS = 30, 100  # after ~5 min, check every 30s; never time out (approval can come any time)

AGENTS = {
    "ops": "You are the operations agent: processes, scheduling, staffing, bookkeeping and internal fixes.",
    "copy": "You are the copy agent: marketing, sales and customer-facing messages.",
    "research": "You are the research agent: options, competitors, numbers and recommendations.",
    "support": "You are the support agent: customer problems, complaints and how to answer them.",
}
ROUTE_SYSTEM = (
    "You are the dispatcher of an AI operations desk for a small business. Read the owner's request and pick"
    " one agent: ops (operations, processes, scheduling, internal notes), copy (marketing and customer-facing"
    " writing), research (analysis, options, competitors), support (customer problems). title: at most 8 words."
    " priority: high only if money or customers are being lost right now. reason: one plain sentence.")
WORK = (
    " A business owner sent the request below. Work it like a senior consultant who ships:"
    " 1) Step 1: write a concrete deliverable they can use today (a numbered plan, message drafts"
    " or a checklist; specific to their business, at most 180 words, short plain lines, no markdown headings)"
    " and save it with one desk.create_note call (text = the deliverable, ticket_id = the ticket id). A human"
    " approves every saved note, so do not give a final answer on that step."
    " Never ask the owner questions; make sensible assumptions.")
FINISH = (" Your deliverable for the request below was approved by a human and saved. Make no tool calls."
          " Reply with final: two sentences, what you did and the first thing the owner should do next.")


class Route(BaseModel):
    agent: str  # ops | copy | research | support
    title: str
    priority: str  # low | normal | high
    reason: str


class Call(BaseModel):
    name: str
    args: dict = {}


class Step(BaseModel):
    thought: str
    tool_calls: list[Call] = []
    final: str = ""


# --- tools ---

class SearchParams(BaseModel):
    query: str
    limit: int = 5


class NoteParams(BaseModel):
    text: str
    ticket_id: int | None = None


SEED = "(source='seed' AND owner IS NULL)"  # shipped samples; a visitor's ticket always has an owner in the demo


@tools.tool("desk.search_tickets", "Search desk tickets by words in the request or title.", SearchParams)
def search_tickets(p: SearchParams) -> dict:
    like = f"%{p.query}%"
    seed_only = f" AND {SEED}" if settings.PUBLIC_DEMO else ""  # a visitor's agent must not read other visitors' tickets
    rows = connect().execute(
        f"SELECT id, title, status FROM tickets WHERE (text LIKE ? OR title LIKE ?){seed_only} ORDER BY id DESC LIMIT ?",
        (like, like, p.limit),
    ).fetchall()
    return {"tickets": [dict(r) for r in rows]}


def _undo_note(result: dict):
    connect().execute("DELETE FROM desk_notes WHERE id=?", (result["note_id"],))


@tools.tool("desk.create_note", "Save a note, optionally on a ticket.", NoteParams, write=True, undo=_undo_note)
def create_note(p: NoteParams) -> dict:
    cur = connect().execute(
        "INSERT INTO desk_notes (ticket_id, text, created_at) VALUES (?,?,?)", (p.ticket_id, p.text, now())
    )
    return {"note_id": cur.lastrowid}


# --- mock LLM: keyword rules, deterministic ---

def _has(text: str, words: str) -> bool:
    return any(w in text.lower() for w in words.split())


def _mock_route(text: str) -> dict:
    agent = next(
        (a for a, w in [("support", "refund broken help issue error complaint"),
                        ("research", "research find compare competitor"),
                        ("copy", "write draft email headline post")] if _has(text, w)),
        "ops",
    )
    return {"agent": agent, "title": text.strip()[:60], "reason": f"keywords point to the {agent} agent",
            "priority": "high" if _has(text, "urgent asap") else "normal"}


def _mock_step(agent: str, text: str, ctx: list) -> dict:
    if ctx:  # a tool already answered: wrap up
        return {"thought": "I have what I need.", "final": f"Done. {agent} agent result: {ctx[-1]}"}
    if agent == "ops" and _has(text, "note log remember"):
        return {"thought": "This needs a note saved.",
                "tool_calls": [{"name": "desk.create_note", "args": {"text": text}}]}
    if agent in ("research", "support"):
        word = max(text.split(), key=len, default="")
        return {"thought": f"Check past tickets about {word!r}.",
                "tool_calls": [{"name": "desk.search_tickets", "args": {"query": word}}]}
    return {"thought": "No tools needed.", "final": f"Handled by the {agent} agent: {text.strip()[:120]}"}


# --- run ---

def _event(tid: int, kind: str, detail) -> None:
    connect().execute(
        "INSERT INTO ticket_events (ticket_id, kind, detail, created_at) VALUES (?,?,?,?)",
        (tid, kind, detail if isinstance(detail, str) else json.dumps(detail), now()),
    )


def _set(tid: int, **cols) -> None:
    sets = ", ".join(f"{k}=?" for k in (*cols, "updated_at"))
    connect().execute(f"UPDATE tickets SET {sets} WHERE id=?", (*cols.values(), now(), tid))


def _fail(tid: int, error: str) -> None:
    _set(tid, status="failed", error=error)
    _event(tid, "error", error)


def _later(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def _for_ticket(fn):
    """Tag the job's LLM calls with its ticket, so the ticket can show what each call cost."""
    def run(payload: dict) -> None:
        tok = llm.ref.set(f"ticket:{payload['ticket_id']}")
        try:
            fn(payload)
        finally:
            llm.ref.reset(tok)
    return run


def _ticket(tid: int):
    return connect().execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone()


@jobs.handler("desk.route")
@_for_ticket
def route_job(payload: dict) -> None:
    t = _ticket(payload["ticket_id"])
    try:
        r = llm.complete_json(ROUTE_SYSTEM, t["text"],
                              Route, lambda: _mock_route(t["text"]), "desk.route")
    except Exception as e:  # same as _run: the ticket records it instead of staying queued
        _fail(t["id"], str(e))
        return
    if r.agent not in AGENTS:
        r.agent = "ops"
    _set(t["id"], agent=r.agent, title=r.title, priority=r.priority)
    _event(t["id"], "route", r.model_dump())
    jobs.enqueue("desk.run", {"ticket_id": t["id"]})


def _run(tid: int, step: int, ctx: list) -> None:
    t = _ticket(tid)
    _set(tid, status="working")
    actor = f"desk:{t['agent']}"
    try:
        while step < MAX_STEPS:
            # after an approved write the agent only wraps up: a fast model otherwise tends to redo the work
            wrap_up = any(isinstance(c, dict) and c.get("status") == "approved" for c in ctx)
            out = llm.complete_json(
                f"{AGENTS[t['agent']]}{FINISH}" if wrap_up else
                f"{AGENTS[t['agent']]}{WORK} Tools: {json.dumps(tools.list_tools())}",
                f"Ticket id: {tid}\nStep: {step + 1}\nRequest: {t['text']}\nContext: {json.dumps(ctx)}",
                Step, lambda: _mock_step(t["agent"], t["text"], ctx), "desk.step")
            step += 1
            _event(tid, "thought", out.thought)
            for c in [] if wrap_up else out.tool_calls:
                _event(tid, "tool_call", c.model_dump())
                res = tools.call_tool(c.name, c.args, actor, ref=f"ticket:{tid}")
                if res["status"] == "paused":
                    _set(tid, status="waiting_approval")
                    _event(tid, "approval_wait", {"action_id": res["action_id"], "tool": c.name})
                    jobs.enqueue("desk.check", {"ticket_id": tid, "action_id": res["action_id"], "step": step,
                                                "ctx": ctx, "n": 0}, _later(CHECK_S))
                    return
                ctx.append(res["result"])
                _event(tid, "tool_result", res["result"])
            if out.final:
                _set(tid, status="done", answer=out.final)
                _event(tid, "final", out.final)
                return
        _fail(tid, f"no final answer after {MAX_STEPS} steps")
    except Exception as e:  # the ticket records it; a job retry would repeat the same steps
        _fail(tid, str(e))


@jobs.handler("desk.run")
@_for_ticket
def run_job(payload: dict) -> None:
    _run(payload["ticket_id"], payload.get("step", 0), payload.get("ctx", []))


@jobs.handler("desk.check")
@_for_ticket
def check_job(payload: dict) -> None:
    tid = payload["ticket_id"]
    a = connect().execute("SELECT * FROM pending_actions WHERE id=?", (payload["action_id"],)).fetchone()
    if a["status"] in ("pending", "running"):
        n = payload["n"] + 1
        jobs.enqueue("desk.check", {**payload, "n": n}, _later(CHECK_S if n <= FAST_CHECKS else SLOW_CHECK_S))
    elif a["status"] in ("approved", "rolled_back"):
        result = json.loads(a["result"])
        _event(tid, "tool_result", result)
        # say what happened, or a fresh step cannot tell its own approved write from new work
        _run(tid, payload["step"], [*payload["ctx"], {"tool": a["tool"], "status": a["status"], "result": result}])
    else:
        _fail(tid, f"action {a['status']}: {a['reason'] or a['error'] or 'no reason given'}")


# --- api ---

router = APIRouter()


class Request(BaseModel):
    text: str = Field(max_length=2000)  # every agent step resends it to the model, so length is spend
    source: str = "web"


def new_request(text: str, source: str, owner: str | None = None) -> int:
    cur = connect().execute(
        "INSERT INTO tickets (text, source, title, owner, created_at, updated_at) VALUES (?,?,?,?,?,?)",
        (text, source, text.strip()[:60], owner, now(), now()),
    )
    jobs.enqueue("desk.route", {"ticket_id": cur.lastrowid})
    return cur.lastrowid


def _visitor(request: HTTPRequest) -> str | None:
    return getattr(request.state, "visitor", None) if settings.PUBLIC_DEMO else None


@router.post("/requests")
def post_request(r: Request, request: HTTPRequest):
    if not r.text.strip():
        raise HTTPException(422, "text is empty")
    return {"ticket_id": new_request(r.text, r.source, _visitor(request))}


@router.get("/tickets")
def list_tickets(request: HTTPRequest):
    if settings.PUBLIC_DEMO:  # seed tickets plus the caller's own
        rows = connect().execute(f"SELECT * FROM tickets WHERE {SEED} OR owner=? ORDER BY id DESC LIMIT 200",
                                 (_visitor(request),))
    else:
        rows = connect().execute("SELECT * FROM tickets ORDER BY id DESC LIMIT 200")
    return [dict(r) for r in rows]


@router.get("/tickets/{tid}")
def get_ticket(tid: int, request: HTTPRequest):
    t = _ticket(tid)
    if t is not None and settings.PUBLIC_DEMO and not (t["source"] == "seed" and t["owner"] is None) \
            and t["owner"] != _visitor(request):
        t = None
    if t is None:
        raise HTTPException(404, "no such ticket")
    events = connect().execute("SELECT * FROM ticket_events WHERE ticket_id=? ORDER BY id", (tid,))
    calls = connect().execute("SELECT id, purpose, provider, model, tokens_in, tokens_out, ok, latency_ms, cost_usd,"
                              " created_at FROM llm_calls WHERE ref=? ORDER BY id", (f"ticket:{tid}",))
    return {**dict(t), "events": [dict(e) for e in events], "calls": [dict(c) for c in calls]}


@router.post("/telegram")
def telegram(update: dict):
    msg = update.get("message") or {}
    text = (msg.get("text") or "").strip()
    if not text:
        return {"ok": True, "ignored": True}
    tid = new_request(text, "telegram")
    chat = str((msg.get("chat") or {}).get("id", ""))
    if settings.TELEGRAM_BOT_TOKEN and chat:  # no outbound call unless configured
        outbox.send("telegram", chat, f"Ticket #{tid}", "Got it, the desk is on it.", ref=f"ticket:{tid}")
    return {"ok": True, "ticket_id": tid}


def seed(conn) -> None:
    if conn.execute("SELECT 1 FROM tickets").fetchone():
        return
    for text, agent, answer in [
        ("Write a short email announcing our new opening hours", "copy", "Draft ready: we now open at 8am."),
        ("Customer says the invoice link is broken", "support", "Sent a fresh invoice link."),
    ]:
        cur = conn.execute(
            "INSERT INTO tickets (text, source, title, agent, priority, status, answer, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,?,?,?)", (text, "seed", text[:60], agent, "normal", "done", answer, now(), now()))
        conn.execute("INSERT INTO ticket_events (ticket_id, kind, detail, created_at) VALUES (?,?,?,?)",
                     (cur.lastrowid, "final", answer, now()))
