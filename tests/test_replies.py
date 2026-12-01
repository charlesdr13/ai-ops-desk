import pytest
from fastapi.testclient import TestClient

from opsdesk import jobs, tools
from opsdesk.app import create_app
from opsdesk.db import connect
from opsdesk.modules import replies


def rows(sql, *args):
    return connect().execute(sql, args).fetchall()


def post(body, thread="t1", who="a@x.example"):
    return TestClient(create_app()).post(
        "/api/replies/inbound",
        json={"from_addr": who, "subject": "Re: hi", "body": body, "thread_id": thread, "campaign": "c1"},
    ).json()


@pytest.mark.parametrize("body,category,drafted", [
    ("Sounds good, let's book a demo", "interested", True),
    ("How does pricing work?", "question", True),
    ("Not now, check back next quarter", "not_now", True),
    ("Not interested, thanks", "not_interested", False),
    ("I am out of office until Monday", "out_of_office", False),
    ("Please unsubscribe me", "unsubscribe", False),
    ("Delivery failed: undeliverable", "bounce", False),
])
def test_each_category_from_the_mock(body, category, drafted):
    r = post(body)
    assert r["category"] == category
    assert bool(r["draft"]) is drafted


def test_unsubscribe_suppresses_and_blocks_drafting_and_sending():
    post("remove me", who="Gone@x.example")
    assert [r["email"] for r in rows("SELECT email FROM suppression")] == ["gone@x.example"]
    later = post("Sounds good, a demo please", thread="t2", who="gone@x.example")
    assert later["draft"] == ""
    connect().execute("UPDATE replies SET draft='hi' WHERE id=?", (later["id"],))
    with pytest.raises(ValueError, match="suppressed"):
        replies.send_reply(later["id"])
    assert not rows("SELECT * FROM outbox")


def test_send_goes_to_the_outbox_with_edited_draft():
    c = TestClient(create_app())
    r = post("Sounds good, a demo please")
    c.put(f"/api/replies/{r['id']}/draft", json={"draft": "Edited by a human"})
    assert c.post(f"/api/replies/{r['id']}/send").status_code == 200
    out = rows("SELECT * FROM outbox")[0]
    assert (out["channel"], out["to_addr"], out["body"], out["status"]) == ("email", "a@x.example", "Edited by a human", "logged")
    assert replies.get(r["id"])["status"] == "sent"
    assert c.post(f"/api/replies/{r['id']}/send").status_code == 409  # no double send


def test_snooze_enqueues_job_at_the_date_and_reminder_reflags(monkeypatch):
    monkeypatch.setattr(jobs, "BACKOFF_S", 0)
    r = post("Not now, check back")
    s = TestClient(create_app()).post(f"/api/replies/{r['id']}/snooze", json={"until": "2999-03-04"}).json()
    job = rows("SELECT * FROM jobs WHERE kind='replies.snooze_due'")[0]
    assert job["run_at"] == "2999-03-04T09:00:00+00:00" and s["status"] == "snoozed"
    assert jobs.run_pending() == 0  # not due yet
    connect().execute("UPDATE jobs SET run_at='2000-01-01T00:00:00+00:00'")
    assert jobs.run_pending() == 1
    assert replies.get(r["id"])["status"] == "needs_answer"
    assert rows("SELECT channel FROM outbox")[0]["channel"] == "telegram"


def test_send_tool_pauses_and_list_tool_reads():
    r = post("Sounds good, a demo please")
    paused = tools.call_tool("replies.send_draft", {"reply_id": r["id"]}, "agent")
    assert paused["status"] == "paused"
    assert not rows("SELECT * FROM outbox")  # nothing sent before approval
    assert tools.approve(paused["action_id"], "alice")["status"] == "approved"
    assert len(rows("SELECT * FROM outbox")) == 1
    listed = tools.call_tool("replies.list", {"category": "interested"}, "agent")["result"]["replies"]
    assert [x["id"] for x in listed] == [r["id"]]


def test_seed_covers_every_category():
    replies.seed(connect())
    replies.seed(connect())  # idempotent
    assert {r["category"] for r in rows("SELECT category FROM replies")} == set(replies.Category.__args__)


def test_concurrent_sends_deliver_once_and_failed_send_restores_status(monkeypatch):
    import threading
    import time

    from opsdesk import outbox
    r = replies.ingest(replies.Inbound(from_addr="a@x.example", body="Sounds good, book a demo", thread_id="t"))
    real = outbox.send
    monkeypatch.setattr(outbox, "send", lambda *a, **k: (time.sleep(0.3), real(*a, **k))[1])
    errs = []

    def go():
        try:
            replies.send_reply(r["id"])
        except ValueError as e:
            errs.append(e)

    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(rows("SELECT * FROM outbox")) == 1 and len(errs) == 1

    r2 = replies.ingest(replies.Inbound(from_addr="b@x.example", body="Sounds good, book a demo", thread_id="t2"))
    monkeypatch.setattr(outbox, "send", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("smtp down")))
    with pytest.raises(RuntimeError):
        replies.send_reply(r2["id"])
    assert replies.get(r2["id"])["status"] == "needs_answer"


def test_real_smtp_failure_keeps_reply_unsent(monkeypatch):
    import smtplib
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")

    def refuse(*a, **k):
        raise ConnectionRefusedError("smtp down")
    monkeypatch.setattr(smtplib, "SMTP", refuse)
    r = replies.ingest(replies.Inbound(from_addr="b@x.example", body="Sounds good, book a demo", thread_id="t2"))
    with pytest.raises(RuntimeError, match="send failed"):
        replies.send_reply(r["id"])
    assert replies.get(r["id"])["status"] == "needs_answer"
