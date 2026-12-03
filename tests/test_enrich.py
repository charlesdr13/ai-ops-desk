import csv
import io

import httpx
import pytest
from fastapi.testclient import TestClient

from opsdesk import jobs, tools
from opsdesk.app import create_app
from opsdesk.db import connect
from opsdesk.modules import enrich

PAGE = "<html><head><title>Acme Freight | Home</title><script>var x=1</script></head><body><h1>Freight and logistics software</h1></body></html>"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(jobs, "BACKOFF_S", 0)
    monkeypatch.setattr(enrich, "fetcher", lambda d: (200, PAGE))
    monkeypatch.setattr(enrich, "resolver", lambda d: ["aspmx.l.google.com"])
    return TestClient(create_app())


def upload(client, body="domain,company\nacme.example,\nbeta.example,Beta Co\n", icp="freight software"):
    r = client.post("/api/enrich/batches", files={"file": ("l.csv", body)}, data={"icp": icp})
    assert r.status_code == 200, r.text
    return r.json()["id"]


@pytest.mark.parametrize("hosts,want", [
    ([], "none"),
    (["aspmx.l.google.com", "alt1.aspmx.l.google.com"], "google"),
    (["acme-com.mail.protection.outlook.com"], "microsoft"),
    (["mx.zoho.eu"], "other"),
])
def test_mail_provider(hosts, want):
    assert enrich.mail_provider(hosts) == want


def test_visible_text_strips_markup_and_caps():
    text = enrich.visible_text("<style>p{}</style><p>Hello &amp; <b>world</b></p><script>bad()</script>" + "x" * 9000)
    assert text.startswith("Hello & world x")
    assert "bad" not in text and len(text) == 6000


def test_batch_runs_and_exports(client):
    bid = upload(client)
    assert jobs.run_pending() == 2
    rows = client.get(f"/api/enrich/batches/{bid}").json()["rows"]
    assert [r["status"] for r in rows] == ["done", "done"]
    assert {r["company_name"] for r in rows} == {"Acme Freight", "Beta Co"}  # title, or the CSV's company
    assert rows[0]["mail_provider"] == "google" and rows[0]["fit_score"] == 100
    r = client.get(f"/api/enrich/batches/{bid}.csv")
    assert r.headers["content-type"].startswith("text/csv")
    out = list(csv.reader(io.StringIO(r.text)))
    assert out[0] == enrich.COLUMNS
    assert {row[0] for row in out[1:]} == {"acme.example", "beta.example"}
    assert client.get("/api/enrich/batches").json()[0]["done"] == 2


def test_fetch_failure_retries_then_fails_with_error(client, monkeypatch):
    calls = []

    def boom(domain):
        calls.append(domain)
        raise httpx.ConnectError("no route")

    monkeypatch.setattr(enrich, "fetcher", boom)
    bid = upload(client, "domain\nacme.example\n")
    jobs.run_pending()
    row = client.get(f"/api/enrich/batches/{bid}").json()["rows"][0]
    assert len(calls) == 3 and row["status"] == "failed" and "no route" in row["error"]
    assert connect().execute("SELECT status FROM jobs").fetchone()["status"] == "failed"


def test_rerun_skips_done_rows(client, monkeypatch):
    bid = upload(client)
    jobs.run_pending()
    seen = []
    monkeypatch.setattr(enrich, "fetcher", lambda d: seen.append(d) or (200, PAGE))
    assert client.post(f"/api/enrich/batches/{bid}/run").json()["queued"] == 0
    # a failed row is the only one picked up again
    connect().execute("UPDATE enrich_rows SET status='failed' WHERE domain='beta.example'")
    assert client.post(f"/api/enrich/batches/{bid}/run").json()["queued"] == 1
    jobs.run_pending()
    assert seen == ["beta.example"]


def test_bad_csv_is_rejected(client):
    r = client.post("/api/enrich/batches", files={"file": ("l.csv", "name\nx\n")})
    assert r.status_code == 400


def test_seed_and_lookup_tool(client):
    enrich.seed(connect())
    enrich.seed(connect())  # idempotent
    assert len(client.get("/api/enrich/batches").json()) == 1
    got = tools.call_tool("enrich.lookup", {"domain": "https://Lumen-Analytics.example/"}, "agent")["result"]
    assert got["found"] and got["fit_score"] == 90
    assert tools.call_tool("enrich.lookup", {"domain": "nope.example"}, "agent")["result"] == {"found": False}


def test_seed_keeps_one_sample_list_after_rename(client):
    enrich.seed(connect())
    connect().execute("UPDATE enrich_batches SET name='Demo batch'")  # a database seeded before the rename
    enrich.seed(connect())
    assert [b["name"] for b in client.get("/api/enrich/batches").json()] == ["Demo batch"]


def test_export_leaves_empty_cells_empty():
    b = connect().execute("INSERT INTO enrich_batches (name) VALUES ('x')").lastrowid
    connect().execute("INSERT INTO enrich_rows (batch_id, domain) VALUES (?, 'a.example')", (b,))
    assert "'" not in enrich.export(b, None).body.decode()
