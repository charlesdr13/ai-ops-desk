import pathlib
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from opsdesk import jobs, llm, tools
from opsdesk.db import connect
from opsdesk.modules import desk


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(jobs, "BACKOFF_S", 0)
    app = FastAPI()
    app.include_router(desk.router, prefix="/api/desk")
    return TestClient(app)


def ticket(tid):
    return dict(connect().execute("SELECT * FROM tickets WHERE id=?", (tid,)).fetchone())


def kinds(tid):
    return [r["kind"] for r in connect().execute("SELECT kind FROM ticket_events WHERE ticket_id=? ORDER BY id", (tid,))]


def test_routing_by_keyword(client):
    ids = {text: client.post("/api/desk/requests", json={"text": text}).json()["ticket_id"]
           for text in ["The login is broken, help", "Write an email about sales", "Remember the new hours"]}
    jobs.run_pending()
    assert [ticket(i)["agent"] for i in ids.values()] == ["support", "copy", "ops"]
    assert "route" in kinds(ids["Remember the new hours"])


def test_paused_write_resumes_after_approve(client):
    tid = client.post("/api/desk/requests", json={"text": "Please note the Friday delivery moved"}).json()["ticket_id"]
    jobs.run_pending()  # route, run
    assert ticket(tid)["status"] == "waiting_approval"
    action = connect().execute("SELECT * FROM pending_actions").fetchone()
    assert action["tool"] == "desk.create_note"
    jobs.run_pending()  # check not due yet
    tools.approve(action["id"], "tester")
    connect().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00+00:00' WHERE kind='desk.check'")
    jobs.run_pending()
    t = ticket(tid)
    assert t["status"] == "done" and "Done." in t["answer"]
    assert connect().execute("SELECT COUNT(*) FROM desk_notes").fetchone()[0] == 1
    assert kinds(tid) == ["route", "thought", "tool_call", "approval_wait", "tool_result", "thought", "final"]


def test_approvals_sample_request_reaches_approval(client):
    sample = (pathlib.Path(__file__).parent.parent / "opsdesk/web/gate.js").read_text().split('const SAMPLE = "')[1].split('"')[0]
    tid = client.post("/api/desk/requests", json={"text": sample}).json()["ticket_id"]
    jobs.run_pending()
    assert ticket(tid)["status"] == "waiting_approval"
    assert connect().execute("SELECT tool FROM pending_actions").fetchone()["tool"] == "desk.create_note"


def test_check_requeues_while_pending(client):
    client.post("/api/desk/requests", json={"text": "log this"})
    jobs.run_pending()
    connect().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00+00:00' WHERE kind='desk.check'")
    jobs.run_pending()
    assert connect().execute("SELECT COUNT(*) FROM jobs WHERE kind='desk.check' AND status='queued'").fetchone()[0] == 1


def test_rejected_write_fails_ticket_with_reason(client):
    tid = client.post("/api/desk/requests", json={"text": "remember this"}).json()["ticket_id"]
    jobs.run_pending()
    tools.reject(connect().execute("SELECT id FROM pending_actions").fetchone()[0], "tester", "not now")
    connect().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00+00:00' WHERE kind='desk.check'")
    jobs.run_pending()
    assert ticket(tid)["status"] == "failed" and "not now" in ticket(tid)["error"]


def test_failing_agent_ends_failed(client, monkeypatch):
    monkeypatch.setattr(desk, "_mock_step", lambda *a: {"thought": "x", "tool_calls": [{"name": "nope.nothing"}]})
    tid = client.post("/api/desk/requests", json={"text": "anything"}).json()["ticket_id"]
    jobs.run_pending()
    assert ticket(tid)["status"] == "failed" and "unknown tool" in ticket(tid)["error"]
    assert kinds(tid)[-1] == "error"


def test_read_tool_and_ticket_api(client):
    tid = client.post("/api/desk/requests", json={"text": "research competitor pricing"}).json()["ticket_id"]
    jobs.run_pending()
    body = client.get(f"/api/desk/tickets/{tid}").json()
    assert body["status"] == "done" and "tool_result" in [e["kind"] for e in body["events"]]
    assert client.get("/api/desk/tickets").json()[0]["id"] == tid
    assert client.get("/api/desk/tickets/999").status_code == 404
    assert client.post("/api/desk/requests", json={"text": " "}).status_code == 422


def test_telegram_webhook(client, monkeypatch):
    r = client.post("/api/desk/telegram", json={"message": {"text": "help, refund please", "chat": {"id": 5}}}).json()
    assert ticket(r["ticket_id"])["source"] == "telegram"
    assert connect().execute("SELECT COUNT(*) FROM outbox").fetchone()[0] == 0  # not configured: no reply
    assert client.post("/api/desk/telegram", json={"edited_message": {}}).json()["ignored"]
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "t")
    monkeypatch.setattr("opsdesk.outbox._telegram", lambda *a: None)
    client.post("/api/desk/telegram", json={"message": {"text": "hi", "chat": {"id": 5}}})
    assert connect().execute("SELECT status FROM outbox").fetchone()[0] == "sent"


def test_undo_note_and_seed(client):
    nid = desk.create_note(desk.NoteParams(text="x"))
    desk._undo_note(nid)
    assert connect().execute("SELECT COUNT(*) FROM desk_notes").fetchone()[0] == 0
    desk.seed(connect())
    assert len(client.get("/api/desk/tickets").json()) == 2


def test_routing_failure_fails_ticket(client, monkeypatch):
    def boom(*a, **k):
        raise llm.LLMError("provider down")
    monkeypatch.setattr(llm, "complete_json", boom)
    tid = client.post("/api/desk/requests", json={"text": "hello"}).json()["ticket_id"]
    jobs.run_pending()
    assert ticket(tid)["status"] == "failed" and "provider down" in ticket(tid)["error"]
    assert kinds(tid)[-1] == "error"


def test_check_polls_fast_and_stops_when_action_not_pending(client):
    tid = client.post("/api/desk/requests", json={"text": "log this"}).json()["ticket_id"]
    jobs.run_pending()
    aid = connect().execute("SELECT id FROM pending_actions").fetchone()[0]
    due = lambda: connect().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00+00:00' WHERE kind='desk.check' AND status='queued'")
    for _ in range(25):  # long past the old 60s backoff cap
        due()
        jobs.run_pending()
    run_at = connect().execute("SELECT run_at FROM jobs WHERE kind='desk.check' AND status='queued'").fetchone()[0]
    assert (datetime.fromisoformat(run_at) - datetime.now(UTC)).total_seconds() <= desk.CHECK_S + 1
    tools.reject(aid, "tester")
    due()
    jobs.run_pending()
    assert ticket(tid)["status"] == "failed"
    assert connect().execute("SELECT COUNT(*) FROM jobs WHERE kind='desk.check' AND status='queued'").fetchone()[0] == 0


def test_seed_is_idempotent(client):
    desk.seed(connect())
    desk.seed(connect())
    assert connect().execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 2


def test_approval_after_a_long_wait_still_resumes_the_ticket(client):
    tid = client.post("/api/desk/requests", json={"text": "log this"}).json()["ticket_id"]
    jobs.run_pending()
    connect().execute("UPDATE jobs SET payload=json_set(payload,'$.n',5000), run_at='2000-01-01T00:00:00+00:00' "
                      "WHERE kind='desk.check' AND status='queued'")
    jobs.run_pending()
    assert ticket(tid)["status"] == "waiting_approval"
    run_at = connect().execute("SELECT run_at FROM jobs WHERE kind='desk.check' AND status='queued'").fetchone()[0]
    assert (datetime.fromisoformat(run_at) - datetime.now(UTC)).total_seconds() > desk.CHECK_S + 1  # slowed down
    tools.approve(connect().execute("SELECT id FROM pending_actions").fetchone()[0], "human")
    connect().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00+00:00' WHERE kind='desk.check' AND status='queued'")
    jobs.run_pending()
    assert ticket(tid)["status"] == "done"


def test_after_approval_agent_only_wraps_up(client, monkeypatch):
    """A real model may try to save the note again after approval; that call is ignored and it finishes."""
    import json as _json
    import httpx
    replies = iter([
        {"agent": "ops", "title": "No-shows", "priority": "high", "reason": "ops"},
        {"thought": "save plan", "tool_calls": [{"name": "desk.create_note", "args": {"text": "plan"}}]},
        {"thought": "again", "tool_calls": [{"name": "desk.create_note", "args": {"text": "plan"}}], "final": "Saved it."},
    ])
    seen = []

    def serve(request):
        seen.append(_json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": _json.dumps(next(replies))}}],
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.0001}})
    monkeypatch.setenv("LLM_PROVIDER", "opengateway")
    monkeypatch.setattr(llm, "transport", httpx.MockTransport(serve))
    tid = client.post("/api/desk/requests", json={"text": "patients no-show"}).json()["ticket_id"]
    jobs.run_pending()
    tools.approve(connect().execute("SELECT id FROM pending_actions").fetchone()[0], "tester")
    connect().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00+00:00' WHERE kind='desk.check'")
    jobs.run_pending()
    t = ticket(tid)
    assert t["status"] == "done" and t["answer"] == "Saved it."
    assert connect().execute("SELECT COUNT(*) FROM pending_actions").fetchone()[0] == 1  # no second note
    assert "Make no tool calls" in seen[2]["messages"][0]["content"]
    body = client.get(f"/api/desk/tickets/{tid}").json()
    assert [c["purpose"] for c in body["calls"]] == ["desk.route", "desk.step", "desk.step"]
    assert all(c["cost_usd"] == 0.0001 for c in body["calls"])
