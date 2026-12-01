import pytest
from fastapi.testclient import TestClient

from opsdesk.app import create_app
from opsdesk.db import connect
from opsdesk.modules import reports

DAY = "2026-12-01"
KEEP = {"jobs", "llm_calls", "pending_actions", "audit_log", "outbox", "reports"}


@pytest.fixture(autouse=True)
def only_core_tables():
    # other installed modules create their tables in migrate(); these tests set up their own
    c = connect()
    c.execute("PRAGMA foreign_keys = OFF")
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        if t not in KEEP:
            c.execute(f"DROP TABLE {t}")


def n(table):
    return connect().execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_digest_on_empty_db_skips_missing_modules():
    reports.tick(DAY)
    body = connect().execute("SELECT body FROM reports").fetchone()[0]
    assert reports.MOCK_SUMMARY in body
    assert "## Approvals\n- waiting for approval: 0" in body
    assert "## LLM\n- calls today: 0" in body  # the summary call is logged after the counts
    assert "## Tickets" not in body and "## Replies" not in body and "## Enrichment" not in body
    assert n("outbox") == 2  # email + telegram, log-only


def test_digest_reads_every_module_table():
    c = connect()
    c.executescript("""
        CREATE TABLE tickets (id INTEGER PRIMARY KEY, status TEXT);
        INSERT INTO tickets (status) VALUES ('open'), ('open'), ('closed');
        CREATE TABLE replies (id INTEGER PRIMARY KEY, category TEXT, status TEXT);
        INSERT INTO replies (category, status) VALUES ('interested', 'new'), ('interested', 'sent'), ('no', 'new');
        CREATE TABLE enrich_rows (id INTEGER PRIMARY KEY, status TEXT);
        INSERT INTO enrich_rows (status) VALUES ('done'), ('done'), ('failed'), ('queued');
        INSERT INTO pending_actions (tool, args, status) VALUES ('t', '{}', 'pending'), ('t', '{}', 'approved');
        INSERT INTO llm_calls (purpose, provider, ok, created_at) VALUES ('x', 'mock', 1, '2026-12-01T01:00:00'),
            ('x', 'openrouter', 0, '2026-12-01T02:00:00'), ('x', 'mock', 1, '2026-11-30T02:00:00');
        INSERT INTO outbox (channel, ref, status) VALUES ('email', 'followup:1', 'logged');
    """)
    body = reports.digest(c, DAY)
    assert "- closed: 1\n- open: 2" in body
    assert "- interested: 2\n- no: 1\n- still need an answer: 2" in body
    assert "- done: 2\n- failed: 1" in body
    assert "## Follow-ups\n- sent: 1" in body
    assert "- waiting for approval: 1" in body
    assert "- calls today: 2\n- errors today: 1" in body


def test_missing_column_skips_section_and_followup_sends_table_wins():
    c = connect()
    c.executescript("""
        CREATE TABLE tickets (id INTEGER PRIMARY KEY);
        CREATE TABLE followup_sends (id INTEGER PRIMARY KEY);
        INSERT INTO followup_sends DEFAULT VALUES;
        INSERT INTO followup_sends DEFAULT VALUES;
    """)
    body = reports.digest(c, DAY)
    assert "## Tickets" not in body
    assert "## Follow-ups\n- sent: 2" in body


def test_tick_builds_once_per_day():
    reports.tick(DAY)
    reports.tick(DAY)
    assert n("reports") == 1 and n("outbox") == 2
    reports.tick("2026-12-02")
    assert n("reports") == 2


def test_api_run_list_and_get():
    client = TestClient(create_app())
    rid = client.post("/api/reports/run").json()["id"]
    assert [r["id"] for r in client.get("/api/reports").json()] == [rid]
    assert client.get(f"/api/reports/{rid}").json()["body"].startswith("# Daily digest ")
    assert client.get("/api/reports/999").status_code == 404
