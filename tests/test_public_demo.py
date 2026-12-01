import smtplib

from fastapi.testclient import TestClient

from opsdesk import cli, outbox
from opsdesk.app import create_app
from opsdesk.db import connect
from opsdesk.modules import enrich


def test_demo_outbox_never_delivers_even_when_configured(monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(smtplib, "SMTP", lambda *a, **k: (_ for _ in ()).throw(AssertionError("delivered")))
    oid = outbox.send("email", "a@x.example", "hi", "body")
    assert connect().execute("SELECT status FROM outbox WHERE id=?", (oid,)).fetchone()[0] == "logged"


def test_demo_fetch_makes_no_request(monkeypatch):
    import httpx
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    monkeypatch.setattr(httpx, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("fetched")))
    status, page = enrich.fetch_page("169.254.169.254")
    assert status == 200 and "fetching is off" in page


def test_demo_rejects_big_or_unsized_bodies(monkeypatch):
    c = TestClient(create_app())
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    big = {"text": "x" * 1_100_000}
    assert c.post("/api/desk/requests", json=big).status_code == 413
    assert c.post("/api/desk/requests", content=iter([b'{"text":"hi"}']),  # streamed: no Content-Length
                  headers={"content-type": "application/json"}).status_code == 413
    assert c.post("/api/desk/requests", json={"text": "log this"}).status_code == 200
    assert c.post("/api/reports/run").status_code == 200  # a button with no body still works
    monkeypatch.setenv("PUBLIC_DEMO", "false")
    assert c.post("/api/desk/requests", json=big).status_code == 200  # off by default


def test_reset_wipes_visitor_data_and_reseeds():
    c = TestClient(create_app())
    c.post("/api/desk/requests", json={"text": "visitor graffiti"})
    cli.reset_demo()
    conn = connect()
    assert "graffiti" not in "\n".join(conn.iterdump())
    assert conn.execute("SELECT COUNT(*) FROM replies").fetchone()[0] > 0  # seeded again



def _resets_over(monkeypatch, hours):
    """Run the worker loop once per fake hour (sleep advances the clock); returns how often it reset."""
    import time
    from opsdesk import jobs
    resets, clock = [], [0.0]
    monkeypatch.setattr(cli, "reset_demo", lambda: resets.append(clock[0]))
    monkeypatch.setattr(jobs, "run_pending", lambda: False)
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])

    def sleep(_):
        clock[0] += 3600
        if clock[0] >= hours * 3600:
            raise StopIteration
    monkeypatch.setattr(time, "sleep", sleep)
    try:
        cli._worker(tick_every=1e9)
    except StopIteration:
        pass
    return [t / 3600 for t in resets]


def test_worker_resets_on_start_and_every_6_hours_only_in_demo(monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    assert _resets_over(monkeypatch, 13) == [0, 6, 12]
    monkeypatch.setenv("PUBLIC_DEMO", "false")
    assert _resets_over(monkeypatch, 13) == []
