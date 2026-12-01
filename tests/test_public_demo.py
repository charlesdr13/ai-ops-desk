import json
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


def _visitor(monkeypatch):
    """A demo client holding its own visitor cookie (Secure cookies are not replayed over http, so set it by hand)."""
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    from opsdesk.modules import desk
    desk.seed(connect())  # no-op when tickets exist
    c = TestClient(create_app())
    vid = c.get("/api/health").cookies["opsdesk_vid"]
    c.cookies.clear()
    c.headers["cookie"] = f"opsdesk_vid={vid}"
    return c


def test_visitors_cannot_read_each_others_tickets(monkeypatch):
    a, b = _visitor(monkeypatch), _visitor(monkeypatch)
    tid = a.post("/api/desk/requests", json={"text": "mine only"}).json()["ticket_id"]
    seeds = {t["id"] for t in a.get("/api/desk/tickets").json() if t["source"] == "seed"}
    assert tid in {t["id"] for t in a.get("/api/desk/tickets").json()}
    assert a.get(f"/api/desk/tickets/{tid}").status_code == 200
    assert tid not in {t["id"] for t in b.get("/api/desk/tickets").json()}
    assert b.get(f"/api/desk/tickets/{tid}").status_code == 404
    assert seeds and seeds <= {t["id"] for t in b.get("/api/desk/tickets").json()}  # seed stays shared
    assert b.get(f"/api/desk/tickets/{min(seeds)}").status_code == 200


def test_cookie_is_hardened_and_malformed_values_are_replaced(monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    r = TestClient(create_app()).get("/api/health", headers={"cookie": "opsdesk_vid=bad value!"})
    sc = r.headers["set-cookie"]
    assert "opsdesk_vid=" in sc and "bad" not in sc
    assert all(x in sc for x in ("HttpOnly", "SameSite=lax", "Secure", "Max-Age=2592000"))
    monkeypatch.setenv("PUBLIC_DEMO", "false")
    assert "set-cookie" not in TestClient(create_app()).get("/api/health").headers


def test_visitors_cannot_see_or_act_on_each_others_approvals(monkeypatch):
    a, b = _visitor(monkeypatch), _visitor(monkeypatch)
    tid = a.post("/api/desk/requests", json={"text": "note this"}).json()["ticket_id"]
    from opsdesk import tools
    conn = connect()
    # the real write path: one action raised by A's ticket, one raised outside the desk
    mine = tools.call_tool("desk.create_note", {"text": "A's draft", "ticket_id": tid}, "desk:ops", ref=f"ticket:{tid}")["action_id"]
    shared = tools.call_tool("desk.create_note", {"text": "shared"}, "mcp")["action_id"]
    for c, sees in ((a, True), (b, False)):
        assert (mine in {x["id"] for x in c.get("/api/gate/pending").json()}) is sees
        assert (mine in {x["action_id"] for x in c.get("/api/gate/audit").json()}) is sees
        assert shared in {x["id"] for x in c.get("/api/gate/pending").json()}
    for verb in ("approve", "reject", "rollback"):
        assert b.post(f"/api/gate/{mine}/{verb}").status_code == 404
    assert conn.execute("SELECT status FROM pending_actions WHERE id=?", (mine,)).fetchone()[0] == "pending"
    assert a.post(f"/api/gate/{mine}/reject").status_code == 200


def test_search_tickets_tool_finds_only_seed_in_demo(monkeypatch):
    from opsdesk.modules.desk import SearchParams, search_tickets
    a = _visitor(monkeypatch)
    a.post("/api/desk/requests", json={"text": "invoice secret"})
    got = search_tickets(SearchParams(query="invoice"))["tickets"]
    assert got and all("secret" not in (t["title"] or "") for t in got)


# review round 1: a desk action is hidden before any link exists, an ownerless ticket hides its actions,
# and a visitor cannot label a ticket a sample

def test_desk_action_without_link_is_hidden(monkeypatch):
    a, b = _visitor(monkeypatch), _visitor(monkeypatch)
    a.post("/api/desk/requests", json={"text": "A private"})
    aid = connect().execute("INSERT INTO pending_actions (tool, args, actor, status) VALUES ('desk.create_note', '{\"text\": \"A private draft\"}', 'desk:ops', 'pending')").lastrowid
    assert aid not in {x["id"] for x in b.get("/api/gate/pending").json()}
    assert b.post(f"/api/gate/{aid}/reject").status_code == 404


def test_ownerless_ticket_hides_its_actions(monkeypatch):
    from opsdesk.modules import desk
    b = _visitor(monkeypatch)
    tid = desk.new_request("pre-migration private request", "web")
    conn = connect()
    aid = conn.execute("INSERT INTO pending_actions (tool, args, actor, status) VALUES ('desk.create_note', '{\"text\": \"private draft\"}', 'desk:ops', 'pending')").lastrowid
    conn.execute("INSERT INTO ticket_events (ticket_id, kind, detail) VALUES (?, 'approval_wait', ?)", (tid, json.dumps({"action_id": aid})))
    assert b.get(f"/api/desk/tickets/{tid}").status_code == 404
    assert aid not in {x["id"] for x in b.get("/api/gate/pending").json()}


def test_visitor_cannot_forge_a_sample(monkeypatch):
    a, b = _visitor(monkeypatch), _visitor(monkeypatch)
    tid = a.post("/api/desk/requests", json={"text": "planted by A", "source": "seed"}).json()["ticket_id"]
    assert b.get(f"/api/desk/tickets/{tid}").status_code == 404


def _action(ref, actor="desk:ops", status="pending"):
    conn = connect()
    aid = conn.execute("INSERT INTO pending_actions (tool, args, actor, status, ref) VALUES ('desk.create_note', '{}', ?, ?, ?)", (actor, status, ref)).lastrowid
    conn.execute("INSERT INTO audit_log (action_id, event, actor, detail) VALUES (?, 'requested', ?, '{}')", (aid, actor))
    return aid


def test_gate_fails_closed_on_every_unprovable_link(monkeypatch):
    from opsdesk.modules import desk
    a, b = _visitor(monkeypatch), _visitor(monkeypatch)
    seed = connect().execute("SELECT id FROM tickets WHERE source='seed' AND owner IS NULL").fetchone()[0]
    ownerless = desk.new_request("legacy private request", "web")
    gone = desk.new_request("deleted later", "web")
    connect().execute("DELETE FROM tickets WHERE id=?", (gone,))
    hidden = [_action(f"ticket:{ownerless}"), _action(f"ticket:{gone}"), _action("ticket:abc"), _action(f"ticket:0{seed}")]
    visible = [_action(f"ticket:{seed}"), _action("replies:5", actor="replies")]
    for c in (a, b):
        for path in ("/api/gate/pending", "/api/gate/audit"):
            seen = {x.get("action_id", x["id"]) for x in c.get(path).json()}
            assert not seen & set(hidden) and set(visible) <= seen, path
        assert c.post(f"/api/gate/{hidden[0]}/approve").status_code == 404
    done = _action(f"ticket:{ownerless}", status="approved")
    assert done not in {x["id"] for x in b.get("/api/gate/approved").json()}
    monkeypatch.delenv("PUBLIC_DEMO")
    off = TestClient(create_app())
    assert {*hidden, *visible} <= {x["id"] for x in off.get("/api/gate/pending").json()}
    assert done in {x["id"] for x in off.get("/api/gate/approved").json()}


def test_migrate_adds_owner_and_ref_to_an_old_db():
    from opsdesk.db import migrate
    conn = connect()
    conn.execute("DROP TABLE pending_actions")
    conn.execute("CREATE TABLE pending_actions (id INTEGER PRIMARY KEY, tool TEXT NOT NULL, args TEXT NOT NULL, actor TEXT,"
                 " status TEXT NOT NULL DEFAULT 'pending', result TEXT, error TEXT, decided_by TEXT, reason TEXT, created_at TEXT, decided_at TEXT)")
    conn.execute("INSERT INTO pending_actions (tool, args) VALUES ('desk.create_note', '{}')")
    conn.execute("DROP TABLE tickets")
    conn.execute("CREATE TABLE tickets (id INTEGER PRIMARY KEY, text TEXT NOT NULL, source TEXT, title TEXT, agent TEXT, priority TEXT,"
                 " status TEXT NOT NULL DEFAULT 'queued', answer TEXT, error TEXT, created_at TEXT, updated_at TEXT)")
    conn.execute("INSERT INTO tickets (text) VALUES ('old')")
    migrate()
    migrate()  # a second run is a no-op
    assert "ref" in {r["name"] for r in conn.execute("PRAGMA table_info(pending_actions)")}
    assert "owner" in {r["name"] for r in conn.execute("PRAGMA table_info(tickets)")}
    assert conn.execute("SELECT count(*) FROM pending_actions").fetchone()[0] == 1
    assert conn.execute("SELECT count(*) FROM tickets").fetchone()[0] == 1
