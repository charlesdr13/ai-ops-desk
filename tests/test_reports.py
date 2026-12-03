import pytest
from fastapi.testclient import TestClient

from opsdesk.app import create_app
from opsdesk import tools
from opsdesk.db import connect
from opsdesk.modules import desk, replies, reports

DAY = "2026-12-01"
KEEP = {"jobs", "llm_calls", "pending_actions", "audit_log", "outbox", "reports"}


@pytest.fixture
def only_core_tables():
    # other installed modules create their tables in migrate(); these tests set up their own
    c = connect()
    c.execute("PRAGMA foreign_keys = OFF")
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if t not in KEEP:
            c.execute(f"DROP TABLE {t}")


def n(table):
    return connect().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


@pytest.mark.usefixtures("only_core_tables")
def test_digest_on_empty_db_skips_missing_modules():
    reports.tick(DAY)
    body = connect().execute("SELECT body FROM reports").fetchone()[0]
    assert reports.MOCK_SUMMARY in body
    assert "## Approvals\n- waiting for approval: 0" in body
    assert "## AI calls\n- calls: 0" in body  # the summary call is logged after the counts
    assert "## Tickets" not in body and "## Replies" not in body and "## Lead research" not in body
    assert n("outbox") == 2  # email + telegram, log-only


def test_digest_reads_every_module_table():
    c = connect()
    desk.seed(c)  # 2 done tickets
    desk.new_request("hello", "web")  # 1 queued
    replies.seed(c)  # 12 replies, 7 of them still needing an answer
    b = c.execute("INSERT INTO enrich_batches (name) VALUES ('b')").lastrowid
    for status in ("done", "done", "failed", "queued"):
        c.execute("INSERT INTO enrich_rows (batch_id, domain, status) VALUES (?,?,?)", (b, f"{status}.example", status))
    c.execute("INSERT INTO fu_sent (enrollment_id, step_id, sent_at) VALUES (1, 1, 'x'), (1, 2, 'x')")
    tools.call_tool("desk.create_note", {"text": "n"}, "t")  # one pending action
    c.executescript("""
        INSERT INTO llm_calls (purpose, provider, ok, created_at) VALUES ('x', 'mock', 1, '2026-01-05T01:00:00'),
            ('x', 'openrouter', 0, '2026-01-05T02:00:00'), ('x', 'mock', 1, '2026-01-04T02:00:00');
    """)
    body = reports.digest(c, "2026-01-05")  # seeding logged LLM calls today, so use another day
    assert "- done: 2\n- queued: 1" in body
    assert "- still need an answer: 7" in body
    assert "- done: 2\n- failed: 1" in body
    assert "## Follow-ups\n- sent: 2" in body
    assert "- waiting for approval: 1" in body
    assert "- calls: 2\n- errors: 1" in body


@pytest.mark.usefixtures("only_core_tables")
def test_missing_column_skips_section():
    connect().execute("CREATE TABLE tickets (id INTEGER PRIMARY KEY)")
    assert "## Tickets" not in reports.digest(connect(), DAY)


def test_tick_builds_previous_full_day_once():
    connect().execute(
        "INSERT INTO llm_calls (purpose, provider, ok, created_at) VALUES ('x', 'mock', 0, '2026-12-01T23:00:00')")
    reports.tick("2026-12-02")  # just after midnight
    reports.tick("2026-12-02")
    assert connect().execute("SELECT day FROM reports").fetchall()[0][0] == DAY
    assert n("reports") == 1 and n("outbox") == 2
    assert "- calls: 1\n- errors: 1" in connect().execute("SELECT body FROM reports").fetchone()[0]
    reports.tick("2026-12-03")
    assert n("reports") == 2


def test_api_run_list_and_get():
    client = TestClient(create_app())
    rid = client.post("/api/reports/run").json()["id"]
    assert [r["id"] for r in client.get("/api/reports").json()] == [rid]
    assert client.get(f"/api/reports/{rid}").json()["body"].startswith("# Daily digest ")
    assert client.get("/api/reports/999").status_code == 404


def test_manual_run_does_not_block_the_daily_build():
    from datetime import UTC, datetime, timedelta
    client = TestClient(create_app())
    client.post("/api/reports/run")
    reports.tick((datetime.now(UTC).date() + timedelta(days=1)).isoformat())
    days = [r[0] for r in connect().execute("SELECT day FROM reports ORDER BY day")]
    yesterday = (datetime.now(UTC).date() - timedelta(days=1)).isoformat()
    assert days == [yesterday, datetime.now(UTC).date().isoformat()]
