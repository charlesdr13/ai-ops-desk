"""Docs bot, Enrichment, Follow-ups and Replies keep one public-demo visitor's data from another."""
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from opsdesk import cli, db, tools
from opsdesk.app import create_app
from opsdesk.db import connect
from opsdesk.modules import enrich, followups


def _visitor(monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "true")
    c = TestClient(create_app())
    vid = c.get("/api/health").cookies["opsdesk_vid"]
    c.cookies.clear()
    c.headers["cookie"] = f"opsdesk_vid={vid}"
    return c


def _two(monkeypatch):
    cli._each_module("seed", connect())
    return _visitor(monkeypatch), _visitor(monkeypatch)


def test_docs_bot_kbs_are_private_and_names_are_not_shared(monkeypatch):
    a, b = _two(monkeypatch)
    api = "/api/docs_bot"
    a.post(f"{api}/kbs", json={"name": "mine"})
    assert a.post(f"{api}/mine/docs", json={"name": "n.md", "text": "Zebra stripes cost 5 dollars."}).json()["chunks"] == 1
    assert [k["name"] for k in a.get(f"{api}/kbs").json()] == ["brightside", "mine"]
    assert [k["name"] for k in b.get(f"{api}/kbs").json()] == ["brightside"]
    for call in (lambda: b.post(f"{api}/mine/docs", json={"name": "x.md", "text": "poison"}),
                 lambda: b.post(f"{api}/mine/ask", json={"question": "zebra stripes"}),
                 lambda: b.get(f"{api}/mine/history"), lambda: b.delete(f"{api}/mine"),
                 lambda: b.post(f"{api}/{a.headers['cookie'].split('=')[1]}:mine/docs", json={"name": "x.md", "text": "poison"})):
        assert call().status_code == 404
    # the same name for B is a separate KB
    b.post(f"{api}/kbs", json={"name": "mine"})
    b.post(f"{api}/mine/docs", json={"name": "n.md", "text": "Giraffe necks cost 9 dollars."})
    assert "Zebra" not in b.post(f"{api}/mine/ask", json={"question": "zebra stripes"}).json()["answer"]
    assert "Zebra" in a.post(f"{api}/mine/ask", json={"question": "zebra stripes cost"}).json()["answer"]
    assert b.delete(f"{api}/mine").status_code == 200
    assert a.get(f"{api}/kbs").json()[1] == {"name": "mine", "chunks": 1}


def test_docs_bot_samples_are_read_only_and_history_is_per_visitor(monkeypatch):
    a, b = _two(monkeypatch)
    api = "/api/docs_bot"
    assert a.post(f"{api}/brightside/docs", json={"name": "x.md", "text": "t"}).status_code == 403
    assert a.delete(f"{api}/brightside").status_code == 403
    assert a.post(f"{api}/kbs", json={"name": "brightside"}).status_code == 409
    q = {"question": "How much does gutter cleaning cost?", "session_id": "s"}
    assert a.post(f"{api}/brightside/ask", json=q).json()["confident"]
    a.post(f"{api}/brightside/ask", json={"question": "what about spaceships", "session_id": "s"})
    assert len(a.get(f"{api}/brightside/history?session_id=s").json()) == 4
    assert b.get(f"{api}/brightside/history?session_id=s").json() == []
    assert len(a.get(f"{api}/handoffs").json()) == 1 and b.get(f"{api}/handoffs").json() == []
    assert a.get(f"{api}/brightside/widget.js").status_code == 200


def test_enrich_batches_are_private(monkeypatch):
    a, b = _two(monkeypatch)
    csv = ("domain,company\nsecret-lead.example,Secret\n", "text/csv")
    bid = a.post("/api/enrich/batches", files={"file": ("l.csv", *csv)}).json()["id"]
    connect().execute("UPDATE enrich_rows SET status='done', summary='A private note' WHERE batch_id=?", (bid,))
    assert a.get(f"/api/enrich/batches/{bid}").status_code == 200 and "secret-lead" in a.get(f"/api/enrich/batches/{bid}.csv").text
    assert bid in {x["id"] for x in a.get("/api/enrich/batches").json()}
    assert bid not in {x["id"] for x in b.get("/api/enrich/batches").json()}
    assert len(b.get("/api/enrich/batches").json()) == 1  # the demo batch
    for url in (f"/api/enrich/batches/{bid}", f"/api/enrich/batches/{bid}.csv"):
        assert b.get(url).status_code == 404
    assert b.post(f"/api/enrich/batches/{bid}/run").status_code == 404
    # the agent tool sees samples only
    assert tools.call_tool("enrich.lookup", {"domain": "secret-lead.example"}, "agent")["result"] == {"found": False}
    assert tools.call_tool("enrich.lookup", {"domain": "northwind-freight.example"}, "agent")["result"]["found"]


def test_followups_quotes_and_enrollments_are_private(monkeypatch):
    a, b = _two(monkeypatch)
    old = (datetime.now(UTC) - timedelta(days=9)).isoformat()
    q = {"ref": "Q-A1", "name": "A Client", "email": "a@x.test", "status": "viewed", "viewed_at": old}
    assert a.post("/api/followups/quotes", json=q).status_code == 200
    assert a.post("/api/followups/quotes", json={**q, "amount": 5}).status_code == 200  # own quote: update
    for ref in ("Q-A1", "Q-1001"):  # another visitor's, and a sample
        r = b.post("/api/followups/quotes", json={**q, "ref": ref, "name": "Hijack"})
        assert r.status_code == 409
    assert connect().execute("SELECT name FROM quotes WHERE ref='Q-A1'").fetchone()[0] == "A Client"
    assert connect().execute("SELECT name FROM quotes WHERE ref='Q-1001'").fetchone()[0] != "Hijack"
    refs = lambda c: {x["ref"] for x in c.get("/api/followups/quotes").json()}
    assert "Q-A1" in refs(a) and "Q-A1" not in refs(b) and "Q-1001" in refs(b)
    followups.tick()  # the scheduler enrolls every owner's quotes
    en = lambda c: {x["name"]: x["id"] for x in c.get("/api/followups/enrollments").json()}
    assert "A Client" in en(a) and "A Client" not in en(b) and "Maren Oyelaran" in en(b)
    eid = en(a)["A Client"]
    assert b.post(f"/api/followups/enrollments/{eid}/status", json={"status": "stopped"}).status_code == 404
    assert a.post(f"/api/followups/enrollments/{eid}/status", json={"status": "stopped"}).status_code == 200
    assert a.get("/api/followups/sequences").json() == b.get("/api/followups/sequences").json()


def test_replies_are_private_and_sample_drafts_are_per_visitor(monkeypatch):
    a, b = _two(monkeypatch)
    mine = a.post("/api/replies/inbound", json={"from_addr": "p@x.test", "body": "Sounds good, book a demo", "thread_id": "t"}).json()["id"]
    ids = lambda c: {x["id"] for x in c.get("/api/replies/list").json()}
    assert mine in ids(a) and mine not in ids(b) and len(ids(b)) == 12
    for call in (lambda: b.put(f"/api/replies/{mine}/draft", json={"draft": "x"}), lambda: b.post(f"/api/replies/{mine}/send"),
                 lambda: b.post(f"/api/replies/{mine}/snooze", json={"until": "2030-01-01"}), lambda: b.post(f"/api/replies/{mine}/handled")):
        assert call().status_code == 404
    assert connect().execute("SELECT status FROM replies WHERE id=?", (mine,)).fetchone()[0] == "needs_answer"
    # a sample's draft: A's wording is seen only by A
    sample = next(x for x in b.get("/api/replies/list").json() if x["draft"])
    original = sample["draft"]
    assert a.put(f"/api/replies/{sample['id']}/draft", json={"draft": "A's secret wording"}).json()["draft"] == "A's secret wording"
    draft = lambda c: next(x for x in c.get("/api/replies/list").json() if x["id"] == sample["id"])["draft"]
    assert draft(a) == "A's secret wording" and draft(b) == original
    assert a.post(f"/api/replies/{sample['id']}/send").status_code == 200
    assert connect().execute("SELECT body FROM outbox WHERE ref=?", (f"reply:{sample['id']}",)).fetchone()[0] == "A's secret wording"
    assert draft(b) == original  # sending does not copy A's wording onto the shared sample
    # the agent tool sees samples only
    assert mine not in {x["id"] for x in tools.call_tool("replies.list", {}, "agent")["result"]["replies"]}


def test_without_public_demo_nothing_is_filtered(monkeypatch):
    monkeypatch.setenv("PUBLIC_DEMO", "false")
    cli._each_module("seed", connect())
    a, b = TestClient(create_app()), TestClient(create_app())
    a.post("/api/docs_bot/kbs", json={"name": "k"})
    a.post("/api/docs_bot/k/docs", json={"name": "n.md", "text": "Zebra stripes."})
    bid = a.post("/api/enrich/batches", files={"file": ("l.csv", "domain\nz.example\n", "text/csv")}).json()["id"]
    rid = a.post("/api/replies/inbound", json={"from_addr": "p@x.test", "body": "demo please", "thread_id": "t"}).json()["id"]
    assert a.post("/api/followups/quotes", json={"ref": "Q-9", "name": "N", "status": "sent"}).status_code == 200
    assert a.post("/api/followups/quotes", json={"ref": "Q-1001", "name": "N2", "status": "sent"}).status_code == 200  # no 409 off the demo
    assert "k" in {x["name"] for x in b.get("/api/docs_bot/kbs").json()}
    assert b.get(f"/api/enrich/batches/{bid}").status_code == 200
    assert b.put(f"/api/replies/{rid}/draft", json={"draft": "edited"}).json()["draft"] == "edited"
    assert b.get("/api/replies/list").json()[0]["owner"] is None
    assert "Q-9" in {x["ref"] for x in b.get("/api/followups/quotes").json()}
    assert b.post("/api/docs_bot/brightside/docs", json={"name": "x.md", "text": "ok"}).status_code == 200


def test_migrate_adds_owner_to_an_existing_database():
    conn = connect()
    for t in ("docs_kbs", "docs_messages", "handoffs", "enrich_batches", "enrich_rows", "fu_enrollments", "quotes", "replies"):
        conn.execute(f"DROP TABLE {t}")
    conn.executescript("CREATE TABLE docs_kbs (name TEXT PRIMARY KEY, created_at TEXT); CREATE TABLE quotes (ref TEXT PRIMARY KEY);")
    db.migrate()
    for t in ("docs_kbs", "docs_messages", "handoffs", "enrich_batches", "enrich_rows", "fu_enrollments", "quotes", "replies"):
        assert "owner" in {r["name"] for r in conn.execute(f"PRAGMA table_info({t})")}, t


def test_an_approved_agent_enrollment_belongs_to_the_ticket_owner(monkeypatch):
    a, b = _two(monkeypatch)
    conn = connect()
    seq = conn.execute("SELECT name FROM fu_sequences LIMIT 1").fetchone()["name"]
    vid = {c: c.headers["cookie"].split("=")[1] for c in (a, b)}
    tid = {c: conn.execute("INSERT INTO tickets (text, source, owner, created_at) VALUES ('t','web',?,'2026-12-02')",
                           (vid[c],)).lastrowid for c in (a, b)}
    args = {"sequence": seq, "name": "Jane Private", "email": "jane@private.test"}

    def approve(c):
        act = tools.call_tool("followups.enroll", args, "agent", ref=f"ticket:{tid[c]}")["action_id"]
        return tools.approve(act, "tester")

    assert approve(a)["status"] == "approved"
    assert "Jane Private" in a.get("/api/followups/enrollments").text
    assert "Jane Private" not in b.get("/api/followups/enrollments").text
    # B enrolling the same contact gets B's own row, never A's (which B could then roll back)
    eb = approve(b)["result"]["enrollment_id"]
    assert eb != approve(a)["result"]["enrollment_id"]
    assert [e["id"] for e in b.get("/api/followups/enrollments").json() if e["name"] == "Jane Private"] == [eb]
    # an action whose ticket is gone stays hidden from everyone
    act = tools.call_tool("followups.enroll", {**args, "email": "ghost@private.test", "name": "Ghost"}, "agent",
                          ref="ticket:999999")["action_id"]
    tools.approve(act, "tester")
    assert "Ghost" not in a.get("/api/followups/enrollments").text
    assert "Ghost" not in b.get("/api/followups/enrollments").text


def test_agent_enrollments_cannot_take_a_quote_ref_or_go_public(monkeypatch):
    a, b = _two(monkeypatch)
    followups.tick()
    conn = connect()
    seq = conn.execute("SELECT s.name FROM fu_enrollments e JOIN fu_sequences s ON s.id=e.sequence_id"
                       " WHERE e.trigger_ref LIKE 'quote:%' LIMIT 1").fetchone()[0]
    vb = b.headers["cookie"].split("=")[1]
    tid = conn.execute("INSERT INTO tickets (text, source, owner, created_at) VALUES ('t','web',?,'2026-12-02')",
                       (vb,)).lastrowid
    squat = {"sequence": seq, "name": "B", "email": "b@x.test", "trigger_ref": "quote:Q-A1"}
    tools.approve(tools.call_tool("followups.enroll", squat, "agent", ref=f"ticket:{tid}")["action_id"], "b")
    old = (datetime.now(UTC) - timedelta(days=9)).isoformat()
    a.post("/api/followups/quotes", json={"ref": "Q-A1", "name": "A Client", "email": "a@x.test",
                                          "status": "viewed", "viewed_at": old})
    followups.tick()
    assert "A Client" in {x["name"] for x in a.get("/api/followups/enrollments").json()}
    # an approved action with no ticket behind it is nobody's, not a public sample
    leak = {"sequence": seq, "name": "Leak Person", "email": "leak@x.test"}
    tools.approve(tools.call_tool("followups.enroll", leak, "agent")["action_id"], "x")
    assert "Leak Person" not in a.get("/api/followups/enrollments").text + b.get("/api/followups/enrollments").text


def test_seed_ticket_agent_cannot_squat_a_visitor_quote(monkeypatch):
    a, b = _two(monkeypatch)
    followups.tick()
    conn = connect()
    seq = conn.execute("SELECT s.name FROM fu_enrollments e JOIN fu_sequences s ON s.id=e.sequence_id"
                       " WHERE e.trigger_ref LIKE 'quote:%' LIMIT 1").fetchone()[0]
    tid = conn.execute("INSERT INTO tickets (text, source, created_at) VALUES ('t','seed','2026-12-02')").lastrowid
    squat = {"sequence": seq, "name": "Squatter", "email": "s@x.test", "trigger_ref": "quote:Q-A1"}
    tools.approve(tools.call_tool("followups.enroll", squat, "agent", ref=f"ticket:{tid}")["action_id"], "b")
    old = (datetime.now(UTC) - timedelta(days=9)).isoformat()
    a.post("/api/followups/quotes", json={"ref": "Q-A1", "name": "A Client", "email": "a@x.test",
                                          "status": "viewed", "viewed_at": old})
    followups.tick()
    assert "A Client" in {x["name"] for x in a.get("/api/followups/enrollments").json()}
    assert "A Client" not in b.get("/api/followups/enrollments").text


def test_api_answers_are_never_cached_by_a_cdn(monkeypatch):
    a, _ = _two(monkeypatch)
    bid = a.post("/api/enrich/batches", files={"file": ("l.csv", "domain,company\nx.example,X\n", "text/csv")}).json()["id"]
    for url in (f"/api/enrich/batches/{bid}.csv", "/api/enrich/batches", "/api/replies/list"):
        assert a.get(url).headers["cache-control"] == "private, no-store", url


def test_pages_and_assets_are_revalidated_after_a_deploy(monkeypatch):
    a, _ = _two(monkeypatch)
    for url in ("/", "/gate.html", "/gate.js", "/style.css"):
        assert a.get(url).headers["cache-control"] == "no-cache", url
