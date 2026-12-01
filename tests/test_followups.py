from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from opsdesk import tools
from opsdesk.app import create_app
from opsdesk.db import connect
from opsdesk.modules import followups as fu

T0 = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)


@pytest.fixture
def api(monkeypatch):
    state = {"now": T0}
    monkeypatch.setattr(fu, "clock", lambda: state["now"])
    client = TestClient(create_app())
    client.advance = lambda days: state.update(now=state["now"] + timedelta(days=days))
    fu.seed(connect())
    connect().execute("DELETE FROM quotes")  # tests bring their own quotes
    return client


def quote(api, ref, status, viewed_days_ago=None, **kw):
    viewed = (T0 - timedelta(days=viewed_days_ago)).isoformat() if viewed_days_ago is not None else None
    body = {"ref": ref, "name": f"Name {ref}", "email": f"{ref}@example.test", "phone": "+15550100",
            "status": status, "viewed_at": viewed, **kw}
    assert api.post("/api/followups/quotes", json=body).status_code == 200


def sent():
    return [(r["channel"], r["to_addr"]) for r in connect().execute("SELECT * FROM outbox ORDER BY id")]


def test_seed_is_idempotent_and_has_default_sequence():
    conn = connect()
    fu.seed(conn)
    fu.seed(conn)
    steps = conn.execute("SELECT day_offset, channel FROM fu_steps ORDER BY day_offset").fetchall()
    assert [(s["day_offset"], s["channel"]) for s in steps] == [(0, "email"), (3, "sms"), (7, "email")]
    assert conn.execute("SELECT count(*) c FROM quotes").fetchone()["c"] == 6


def test_seven_day_rule_enrolls_only_the_right_quotes(api):
    quote(api, "old", "viewed", 7)
    quote(api, "fresh", "viewed", 6)
    quote(api, "unseen", "sent")
    quote(api, "won", "accepted", 20)
    quote(api, "lost", "declined", 20)
    fu.tick()
    assert [e["trigger_ref"] for e in api.get("/api/followups/enrollments").json()] == ["quote:old"]
    api.advance(1)  # "fresh" reaches 7 days
    fu.tick()
    assert sorted(e["trigger_ref"] for e in api.get("/api/followups/enrollments").json()) == ["quote:fresh", "quote:old"]


def test_steps_fire_on_the_right_day_and_only_once(api):
    quote(api, "q", "viewed", 8)
    fu.tick()
    fu.tick()  # idempotent
    assert sent() == [("email", "q@example.test")]
    api.advance(2)
    fu.tick()
    assert len(sent()) == 1
    api.advance(1)  # day 3
    fu.tick()
    fu.tick()
    assert sent()[1:] == [("sms", "+15550100")]
    api.advance(4)  # day 7
    fu.tick()
    assert [c for c, _ in sent()] == ["email", "sms", "email"]
    assert api.get("/api/followups/enrollments").json()[0]["status"] == "done"


def test_listing_shows_next_step_and_date(api):
    quote(api, "q", "viewed", 8)
    fu.tick()
    e = api.get("/api/followups/enrollments").json()[0]
    assert (e["next_channel"], e["next_due"]) == ("sms", (T0 + timedelta(days=3)).isoformat())


def test_accepted_quote_stops_the_sequence(api):
    quote(api, "q", "viewed", 8)
    fu.tick()
    quote(api, "q", "accepted")
    api.advance(3)
    fu.tick()
    assert len(sent()) == 1
    e = api.get("/api/followups/enrollments").json()[0]
    assert (e["status"], e["stop_reason"]) == ("converted", "quote accepted")


def test_suppression_stops_the_sequence(api):
    connect().execute("CREATE TABLE IF NOT EXISTS suppression (email TEXT PRIMARY KEY)")
    quote(api, "q", "viewed", 8)
    fu.tick()
    connect().execute("INSERT INTO suppression (email) VALUES ('Q@example.test')")
    api.advance(3)
    fu.tick()
    assert len(sent()) == 1
    assert api.get("/api/followups/enrollments").json()[0]["stop_reason"] == "suppressed"


def test_works_without_a_suppression_table(api):
    quote(api, "q", "viewed", 8)
    fu.tick()
    assert len(sent()) == 1


def test_manual_stop_and_missing_phone_skips_sms(api):
    quote(api, "nophone", "viewed", 8, phone="")
    fu.tick()
    api.advance(3)
    fu.tick()
    assert [c for c, _ in sent()] == ["email"]  # sms skipped, not retried
    quote(api, "other", "viewed", 8)
    fu.tick()
    eid = next(e["id"] for e in api.get("/api/followups/enrollments").json() if e["trigger_ref"] == "quote:other")
    assert api.post(f"/api/followups/enrollments/{eid}/status", json={"status": "stopped"}).status_code == 200
    assert api.post(f"/api/followups/enrollments/{eid}/status", json={"status": "stopped"}).status_code == 404


def test_quote_upsert_validates_and_updates(api):
    assert api.post("/api/followups/quotes", json={"ref": "x", "name": "n", "status": "lost"}).status_code == 422
    quote(api, "x", "sent")
    quote(api, "x", "viewed", 2, amount=99)
    rows = api.get("/api/followups/quotes").json()
    assert [(r["status"], r["amount"]) for r in rows] == [("viewed", 99)]


def test_enroll_tool_is_paused_then_enrolls_once(api):
    args = {"sequence": "Unaccepted quote", "name": "Dana Okafor", "email": "dana@example.test"}
    paused = tools.call_tool("followups.enroll", args, "agent")
    assert paused["status"] == "paused"
    assert not api.get("/api/followups/enrollments").json()
    res = tools.approve(paused["action_id"], "alice")
    assert res["status"] == "approved"
    fu.tick()
    assert sent() == [("email", "dana@example.test")]
    tools.rollback(paused["action_id"], "alice")
    assert api.get("/api/followups/enrollments").json()[0]["stop_reason"] == "rolled back"


def test_personalized_step_goes_through_the_llm(api):
    quote(api, "q", "viewed", 8)
    fu.tick()
    api.advance(7)
    fu.tick()
    body = connect().execute("SELECT body FROM outbox ORDER BY id DESC LIMIT 1").fetchone()["body"]
    assert body.startswith("Hi Name q,")  # mock returns the filled template
    assert connect().execute("SELECT count(*) c FROM llm_calls WHERE purpose='followups.personalize'").fetchone()["c"] == 1
