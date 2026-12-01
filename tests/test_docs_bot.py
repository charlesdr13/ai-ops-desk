import pytest
from fastapi.testclient import TestClient

from opsdesk import tools
from opsdesk.app import create_app
from opsdesk.db import connect
from opsdesk.modules import docs_bot as d


@pytest.fixture
def client():
    d._index.clear()
    return TestClient(create_app())


def upload(client, kb, name, text):
    client.post("/api/docs_bot/kbs", json={"name": kb})
    return client.post(f"/api/docs_bot/{kb}/docs", json={"name": name, "text": text})


def test_chunking_size_and_overlap():
    text = " ".join(f"word{i}" for i in range(400))
    chunks = d.chunk_text(text)
    assert len(chunks) > 1 and all(len(c) <= 800 for c in chunks)
    assert chunks[0].split()[-1] in chunks[1].split()  # overlap: the end of one chunk starts the next
    assert d.chunk_text("short") == ["short"] and d.chunk_text("  ") == []


def test_bm25_ranks_toy_corpus():
    idx = d.BM25([(1, "plumbing repair costs"), (2, "gutter cleaning price list"), (3, "we clean gutters and drains")])
    assert idx.search("gutter cleaning price")[0][0] == 2
    assert idx.search("plumbing")[0][0] == 1
    assert idx.search("zebra") == []


def test_faq_csv_becomes_one_chunk_per_row(client):
    r = upload(client, "k", "faq.csv", "question,answer\nDo you insure?,Yes fully.\nWarranty?,90 days.\n")
    assert r.json() == {"chunks": 2}
    assert upload(client, "k", "bad.csv", "a,b\n1,2\n").status_code == 422


def test_answer_cites_real_chunk_and_keeps_history(client):
    upload(client, "k", "a.md", "We open at nine. Gutter cleaning costs $90 to $180 for a typical home.")
    upload(client, "k", "b.md", "Plumbers are insured.")
    r = client.post("/api/docs_bot/k/ask", json={"question": "How much is gutter cleaning?", "session_id": "s1"}).json()
    assert r["confident"] and "$90 to $180" in r["answer"]
    stored = {row["id"]: row["source"] for row in connect().execute("SELECT id, source FROM docs_chunks")}
    assert [stored[c["id"]] for c in r["citations"]] == ["a.md"]
    assert f"[{r['citations'][0]['id']}]" in r["answer"]
    hist = client.get("/api/docs_bot/k/history", params={"session_id": "s1"}).json()
    assert [h["role"] for h in hist] == ["user", "bot"]


def test_dont_know_creates_handoff(client):
    upload(client, "k", "a.md", "Gutter cleaning costs $90.")
    r = client.post("/api/docs_bot/k/ask", json={"question": "Do you sell spaceships?", "session_id": "s2"}).json()
    assert not r["confident"] and r["citations"] == [] and "human" in r["answer"]
    rows = client.get("/api/docs_bot/handoffs").json()
    assert [(h["id"], h["question"], h["status"]) for h in rows] == [(r["handoff_id"], "Do you sell spaceships?", "open")]


def test_unconfident_model_and_fake_citations_are_not_trusted(client, monkeypatch):
    upload(client, "k", "a.md", "Gutter cleaning costs $90.")
    for reply in ({"answer": "x", "citations": [999], "confident": True}, {"answer": "x", "citations": [1], "confident": False}):
        monkeypatch.setattr(d, "complete_json", lambda *a, reply=reply, **k: d.Answer(**reply))
        r = client.post("/api/docs_bot/k/ask", json={"question": "gutter cleaning cost"}).json()
        assert not r["confident"] and r["handoff_id"]


def test_reupload_invalidates_index(client):
    upload(client, "k", "a.md", "Gutter cleaning costs $90.")
    q = {"question": "Do you service Oakfield?"}
    assert not client.post("/api/docs_bot/k/ask", json=q).json()["confident"]
    upload(client, "k", "b.md", "We service Oakfield and Riverton.")
    assert client.post("/api/docs_bot/k/ask", json=q).json()["confident"]


def test_unknown_kb_404_and_widget_served(client):
    assert client.post("/api/docs_bot/nope/ask", json={"question": "hi"}).status_code == 404
    upload(client, "k", "a.md", "hello")
    w = client.get("/api/docs_bot/k/widget.js")
    assert "javascript" in w.headers["content-type"] and "/ask" not in w.text.replace('"ask"', "")
    assert client.post("/api/docs_bot/k/ask", json={"question": "hi"}).headers["access-control-allow-origin"] == "*"


def test_seed_is_idempotent_and_answers(client):
    d.seed(connect())
    d.seed(connect())
    assert [k["name"] for k in client.get("/api/docs_bot/kbs").json()] == ["brightside"]
    r = client.post("/api/docs_bot/brightside/ask", json={"question": "How much does gutter cleaning cost?"}).json()
    assert r["confident"] and "$90" in r["answer"]


def test_ask_tool_is_read_only(client):
    upload(client, "k", "a.md", "Gutter cleaning costs $90.")
    out = tools.call_tool("docs_bot.ask", {"kb": "k", "question": "gutter cleaning cost"}, "agent")
    assert out["status"] == "ok" and out["result"]["confident"]
    tools.call_tool("docs_bot.ask", {"kb": "k", "question": "spaceships"}, "agent")
    assert connect().execute("SELECT COUNT(*) FROM handoffs").fetchone()[0] == 0


def test_off_topic_question_with_one_shared_word_hands_off(client):
    from opsdesk.modules.docs_bot import add_doc, ask
    add_doc(connect(), "kb1", "faq.md", "Repairs carry a 90 day warranty on parts and labour.")
    r = ask("kb1", "Can you repair my car transmission?", "s-off")
    assert r["confident"] is False and r["handoff_id"]


def test_answer_skips_headings_and_faq_question_lines():
    from opsdesk.modules.docs_bot import _best_sentence
    assert _best_sentence("Q: Do you offer a warranty?\nA: Repairs carry a 90 day warranty.", "Do you offer a warranty?") == "Repairs carry a 90 day warranty."
    assert _best_sentence("## Service area\nWe serve Riverton and Oakfield.", "Which areas do you serve?") == "We serve Riverton and Oakfield."


def test_mock_confidence_on_seed_kb(client):
    d.seed(connect())
    for q in ("How much is the emergency call-out fee?", "Do you offer a warranty?", "Which areas do you serve?"):
        assert d.ask("brightside", q, "s", record=False)["confident"], q
    for q in ("How much does a car repair cost?", "Can you repair my car transmission?"):
        assert not d.ask("brightside", q, "s")["confident"], q


def test_chunks_deleted_elsewhere_do_not_crash(client):
    c = connect()
    d.add_doc(c, "k", "a.md", "Gutter cleaning costs 90 dollars.")
    assert d.ask("k", "gutter cleaning", "s", record=False)["confident"]
    c.execute("DELETE FROM docs_chunks")  # as another process would
    assert not d.ask("k", "gutter cleaning", "s", record=False)["confident"]
