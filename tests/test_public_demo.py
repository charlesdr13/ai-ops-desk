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
    assert c.post("/api/desk/requests", json=big).status_code == 422  # off by default: the field's own limit answers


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


def test_demo_rate_limits_writes_per_ip(monkeypatch):
    c = TestClient(create_app())
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    me, other = {"cf-connecting-ip": "203.0.113.5"}, {"cf-connecting-ip": "203.0.113.6"}
    codes = [c.post("/api/desk/requests", json={"text": "x"}, headers=me).status_code for _ in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429
    assert c.get("/api/desk/tickets", headers=me).status_code == 200  # reads stay open
    assert c.post("/api/desk/requests", json={"text": "x"}, headers=other).status_code == 200
    monkeypatch.setenv("PUBLIC_DEMO", "false")
    assert c.post("/api/desk/requests", json={"text": "x"}, headers=me).status_code == 200


def test_proxy_names_the_visitor_only_with_the_secret(monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    monkeypatch.setenv("PROXY_SECRET", "s3cret")
    c = TestClient(create_app())
    post = lambda h: c.post("/api/reports/run", headers={"cf-connecting-ip": "198.51.100.1", **h}).status_code
    assert [post({"x-proxy-secret": "s3cret", "x-visitor-ip": "203.0.113.7"}) for _ in range(30)] == [200] * 30
    assert post({"x-proxy-secret": "s3cret", "x-visitor-ip": "203.0.113.7"}) == 429
    assert post({"x-proxy-secret": "s3cret", "x-visitor-ip": "203.0.113.8"}) == 200  # another visitor, same proxy
    assert post({"x-proxy-secret": "wrong", "x-visitor-ip": "203.0.113.9"}) == 200  # header ignored: counts the proxy
    assert [post({"x-visitor-ip": f"10.1.0.{i}"}) for i in range(30)][-1] == 429  # faked without the secret: one bucket


def test_reset_keeps_the_spend_ledger():
    connect().execute("INSERT INTO llm_calls (provider, ok, cost_usd, created_at) VALUES ('opengateway', 1, 0.4, 'x')")
    cli.reset_demo()
    assert connect().execute("SELECT SUM(cost_usd) FROM llm_calls").fetchone()[0] == 0.4


def test_rate_limit_memory_drops_only_idle_visitors(monkeypatch):
    import opsdesk.app as appmod
    monkeypatch.setattr(appmod, "DEMO_IPS_KEPT", 5)
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    c = TestClient(create_app())
    post = lambda ip: c.post("/api/reports/run", headers={"cf-connecting-ip": ip}).status_code
    assert [post("1.1.1.1") for _ in range(30)] == [200] * 30
    for i in range(10):  # more distinct addresses than the limiter keeps
        post(f"10.0.0.{i}")
    assert post("1.1.1.1") == 429  # an active visitor's window survives the pruning


def test_reset_detaches_old_calls_from_reused_ticket_ids():
    connect().execute("INSERT INTO llm_calls (provider, ok, cost_usd, ref, created_at) VALUES ('opengateway', 1, 0.2, 'ticket:1', 'x')")
    cli.reset_demo()
    assert connect().execute("SELECT ref FROM llm_calls WHERE cost_usd = 0.2").fetchone()[0] is None


def test_demo_rejects_long_desk_text():
    r = TestClient(create_app()).post("/api/desk/requests", json={"text": "a" * 2001})
    assert r.status_code == 422


def test_llm_stats_never_shows_the_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "opengateway")
    monkeypatch.setenv("OPENGATEWAY_API_KEY", "og-secret-value")
    from opsdesk.db import now
    connect().executemany("INSERT INTO llm_calls (provider, ok, tokens_in, tokens_out, latency_ms, cost_usd, created_at)"
                          " VALUES ('opengateway', ?, 10, 5, ?, 0.001, ?)", [(1, 800, now()), (1, 1200, now()), (0, None, now())])
    r = TestClient(create_app()).get("/api/llm/stats")
    assert "og-secret" not in r.text
    s = r.json()
    assert s["model"] == "deepseek/deepseek-v4.1-flash-ultrafast" and s["calls_today"] == 2
    assert s["cost_today_usd"] == 0.003 and s["tokens_today"] == 45 and s["p50_latency_ms"] == 1200
