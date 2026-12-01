"""Docs chatbot: answers only from a knowledge base's own chunks, cites them, hands off when unsure."""
import csv
import io
import json
import math
import re
from collections import Counter

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel

from opsdesk import visitor
from opsdesk.config import settings
from opsdesk.db import connect, now
from opsdesk.llm import complete_json
from opsdesk.tools import tool

NAV = {"title": "Docs bot", "page": "docs_bot.html"}
SCHEMA = """
-- a visitor's KB is stored under the key "<visitor>:<name>" (owner set), so two visitors can use one name; samples keep the bare name
CREATE TABLE IF NOT EXISTS docs_kbs (name TEXT PRIMARY KEY, created_at TEXT, owner TEXT);
CREATE TABLE IF NOT EXISTS docs_chunks (
    id INTEGER PRIMARY KEY, kb TEXT NOT NULL, source TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS docs_messages (
    id INTEGER PRIMARY KEY, kb TEXT, session_id TEXT, role TEXT,  -- user | bot
    text TEXT, citations TEXT, created_at TEXT, owner TEXT);
CREATE TABLE IF NOT EXISTS handoffs (
    id INTEGER PRIMARY KEY, kb TEXT, session_id TEXT, question TEXT,
    status TEXT NOT NULL DEFAULT 'open', created_at TEXT, owner TEXT);
"""
OWNED = ("docs_kbs", "docs_messages", "handoffs")

CHUNK_SIZE, OVERLAP = 800, 100
TOP_K, MIN_SCORE, HISTORY = 3, 0.2, 6
K1, B = 1.5, 0.75
STOP = set("a an and are as at be by can do does for from how i in is it my of on or the to we what when where which who will with you your much many get need".split())
DONT_KNOW = "I don't know the answer to that from our documents. I have passed your question to a human."


def tokens(text: str) -> list[str]:
    # crude plural stemming ("costs" = "cost"); shortcut: no real stemmer, upgrade if recall suffers
    return [w.removesuffix("s") if len(w) > 3 else w for w in re.findall(r"\w+", text.lower()) if w not in STOP]


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = OVERLAP) -> list[str]:
    """Windows of about `size` chars cut at whitespace, each starting `overlap` chars before the last end."""
    text, out, start = text.strip(), [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text) and (cut := text.rfind(" ", start + size // 2, end)) > 0:
            end = cut
        out.append(text[start:end].strip())
        if end == len(text):
            break
        start = max(end - overlap, start + 1)
    return [c for c in out if c]


class BM25:
    def __init__(self, docs: list[tuple[int, str]]):
        self.ids = [i for i, _ in docs]
        self.tf = [Counter(tokens(t)) for _, t in docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = sum(self.len) / len(docs) if docs else 0
        df = Counter(w for c in self.tf for w in c)
        n = len(docs)
        self.idf = {w: math.log(1 + (n - d + 0.5) / (d + 0.5)) for w, d in df.items()}

    def search(self, query: str, k: int = TOP_K) -> list[tuple[int, float]]:
        terms = set(tokens(query)) & self.idf.keys()
        scored = []
        for i, c in enumerate(self.tf):
            s = sum(
                self.idf[w] * c[w] * (K1 + 1) / (c[w] + K1 * (1 - B + B * self.len[i] / self.avg))
                for w in terms if w in c
            )
            if s > 0:
                scored.append((self.ids[i], s))
        return sorted(scored, key=lambda x: -x[1])[:k]


_index: dict[str, tuple[tuple, BM25]] = {}  # per-process cache, keyed by the KB's (chunk count, max id) so other processes' edits show up


def _bm25(conn, kb: str) -> BM25:
    sig = tuple(conn.execute("SELECT COUNT(*), MAX(id) FROM docs_chunks WHERE kb=?", (kb,)).fetchone())
    if kb not in _index or _index[kb][0] != sig:
        docs = [(r["id"], r["text"]) for r in conn.execute("SELECT id, text FROM docs_chunks WHERE kb=?", (kb,))]
        _index[kb] = (sig, BM25(docs))
    return _index[kb][1]


def add_doc(conn, kb: str, source: str, text: str, owner: str | None = None) -> int:
    """Chunk and store a document (FAQ CSV when the name ends in .csv). Returns the chunk count."""
    if source.lower().endswith(".csv"):
        rows = list(csv.DictReader(io.StringIO(text)))
        if not rows or not {"question", "answer"} <= set(rows[0]):
            raise ValueError("FAQ CSV needs a header row with question,answer")
        pieces = [c for r in rows for c in chunk_text(f"Q: {r['question']}\nA: {r['answer']}")]
    else:
        pieces = chunk_text(text)
    conn.execute("INSERT OR IGNORE INTO docs_kbs (name, created_at, owner) VALUES (?,?,?)", (kb, now(), owner))
    for p in pieces:
        conn.execute("INSERT INTO docs_chunks (kb, source, text) VALUES (?,?,?)", (kb, source, p))
    _index.pop(kb, None)
    return len(pieces)


class Answer(BaseModel):
    answer: str
    citations: list[int]
    confident: bool


def _best_sentence(text: str, question: str) -> str:
    q = set(tokens(question))
    sentences = [s.strip().removeprefix("A: ") for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 2]
    # headings and FAQ question lines echo the question instead of answering it
    sentences = [s for s in sentences if not s.startswith(("#", "Q: "))] or sentences
    return max(sentences, key=lambda s: len(q & set(tokens(s))), default=text)


def _coverage(question: str, text: str) -> float:
    q = set(tokens(question))
    return len(q & set(tokens(text))) / len(q) if q else 0.0


def ask(kb: str, question: str, session_id: str, record: bool = True, owner: str | None = None) -> dict:
    conn = connect()
    hits = _bm25(conn, kb).search(question)
    hits = [h for h in hits if h[1] >= MIN_SCORE]
    rows = [conn.execute("SELECT id, source, text FROM docs_chunks WHERE id=?", (i,)).fetchone() for i, _ in hits]
    chunks = [dict(r) for r in rows if r]  # a chunk deleted since indexing is skipped
    hist = conn.execute(
        "SELECT role, text FROM docs_messages WHERE kb=? AND session_id=? AND owner IS ? ORDER BY id DESC LIMIT ?",
        (kb, session_id, owner, HISTORY),
    ).fetchall()[::-1]
    out = Answer(answer=DONT_KNOW, citations=[], confident=False)
    if chunks:
        out = complete_json(
            "You answer a business's customer questions using ONLY the numbered sources. "
            "Cite the ids you used. If the sources do not answer the question, set confident to false.",
            "Sources:\n" + "\n".join(f"[{c['id']}] {c['text']}" for c in chunks)
            + "\n\nConversation so far:\n" + "\n".join(f"{h['role']}: {h['text']}" for h in hist)
            + f"\n\nQuestion: {question}",
            Answer,
            lambda: {
                "answer": f"{_best_sentence(chunks[0]['text'], question)} [{chunks[0]['id']}]",
                "citations": [chunks[0]["id"]],
                # mock stands in for a cautious model: unsure unless most question words are in the source
                "confident": _coverage(question, chunks[0]["text"]) >= 0.75,
            },
            "docs_bot.ask",
        )
    cited = [c for c in chunks if c["id"] in out.citations]  # only real, retrieved chunks
    known = out.confident and bool(cited)
    result = {
        "answer": out.answer if known else DONT_KNOW, "confident": known,
        "citations": cited if known else [], "handoff_id": None,
    }
    if record:
        if not known:
            result["handoff_id"] = conn.execute(
                "INSERT INTO handoffs (kb, session_id, question, created_at, owner) VALUES (?,?,?,?,?)",
                (kb, session_id, question, now(), owner),
            ).lastrowid
        for role, text, cites in (("user", question, []), ("bot", result["answer"], [c["id"] for c in result["citations"]])):
            conn.execute(
                "INSERT INTO docs_messages (kb, session_id, role, text, citations, created_at, owner) VALUES (?,?,?,?,?,?,?)",
                (kb, session_id, role, text, json.dumps(cites), now(), owner),
            )
    return result


class AskParams(BaseModel):
    kb: str
    question: str


@tool("docs_bot.ask", "Answer a question from a knowledge base, with citations (read only)", AskParams)
def _ask_tool(p: AskParams) -> dict:
    return ask(p.kb, p.question, "desk", record=False)


router = APIRouter()


class KBIn(BaseModel):
    name: str


class DocIn(BaseModel):
    name: str  # file name; .csv is read as an FAQ
    text: str


class AskIn(BaseModel):
    question: str
    session_id: str = "web"


def _need_kb(conn, kb: str):
    if not conn.execute("SELECT 1 FROM docs_kbs WHERE name=?", (kb,)).fetchone():
        raise HTTPException(404, f"no knowledge base {kb!r}")


def _key(conn, request: Request, kb: str, writable: bool = False) -> str:
    """The stored key of the KB `kb` for this visitor: the sample of that name, else their own; 404 if neither."""
    if not settings.PUBLIC_DEMO:
        return kb
    if conn.execute("SELECT 1 FROM docs_kbs WHERE name=? AND owner IS NULL", (kb,)).fetchone():
        if writable:
            raise HTTPException(403, "public demo: sample knowledge bases are read only; create your own")
        return kb
    key = f"{visitor.of(request)}:{kb}"
    _need_kb(conn, key)
    return key


@router.get("/kbs")
def list_kbs(request: Request):
    cond, args = visitor.where(request, "k.owner")
    return [dict(r) for r in connect().execute(
        "SELECT CASE WHEN k.owner IS NULL THEN k.name ELSE substr(k.name, length(k.owner) + 2) END AS name, COUNT(c.id) AS chunks"
        f" FROM docs_kbs k LEFT JOIN docs_chunks c ON c.kb=k.name WHERE {cond} GROUP BY k.name ORDER BY 1", args)]


@router.post("/kbs")
def create_kb(body: KBIn, request: Request):
    name = body.name.strip()
    if not re.fullmatch(r"[\w-]{1,60}", name):
        raise HTTPException(422, "name: letters, digits, - and _ only")
    conn, v = connect(), visitor.of(request)
    if v and conn.execute("SELECT 1 FROM docs_kbs WHERE name=? AND owner IS NULL", (name,)).fetchone():
        raise HTTPException(409, f"{name!r} is a sample knowledge base; pick another name")
    conn.execute("INSERT OR IGNORE INTO docs_kbs (name, created_at, owner) VALUES (?,?,?)", (f"{v}:{name}" if v else name, now(), v))
    return {"name": name}


@router.delete("/{kb}")
def delete_kb(kb: str, request: Request):
    conn = connect()
    key = _key(conn, request, kb, writable=True)
    _need_kb(conn, key)
    for t in ("docs_chunks", "docs_messages"):
        conn.execute(f"DELETE FROM {t} WHERE kb=?", (key,))
    conn.execute("DELETE FROM docs_kbs WHERE name=?", (key,))
    _index.pop(key, None)
    return {"deleted": kb}


@router.post("/{kb}/docs")
def upload(kb: str, body: DocIn, request: Request):
    conn = connect()
    key = _key(conn, request, kb, writable=True)
    _need_kb(conn, key)
    try:
        return {"chunks": add_doc(conn, key, body.name, body.text, visitor.of(request))}
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/handoffs")
def handoffs(request: Request):
    cond, args = visitor.where(request)
    v = visitor.of(request)
    return [{**dict(r), "kb": r["kb"].removeprefix(f"{v}:") if v else r["kb"]}
            for r in connect().execute(f"SELECT * FROM handoffs WHERE {cond} ORDER BY id DESC", args)]


@router.get("/{kb}/history")
def history(kb: str, request: Request, session_id: str = "web"):
    conn = connect()
    return [dict(r) for r in conn.execute(
        "SELECT role, text, citations FROM docs_messages WHERE kb=? AND session_id=? AND owner IS ? ORDER BY id",
        (_key(conn, request, kb), session_id, visitor.of(request)))]


@router.options("/{kb}/ask")
def ask_preflight(kb: str):
    return Response(headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "content-type"})


@router.post("/{kb}/ask")
def ask_endpoint(kb: str, body: AskIn, request: Request, response: Response):
    response.headers["Access-Control-Allow-Origin"] = "*"  # the widget runs on the customer's own site
    conn = connect()
    key = _key(conn, request, kb)
    _need_kb(conn, key)
    return ask(key, body.question, body.session_id, owner=visitor.of(request))


WIDGET = """(function () {
  var base = document.currentScript.src.replace(/widget\\.js.*$/, ""), sid = "w" + Math.random().toString(36).slice(2);
  var box = document.createElement("div");
  box.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:99999;font:14px system-ui,sans-serif";
  var panel = document.createElement("div");
  panel.style.cssText = "display:none;width:min(340px,calc(100vw - 32px));height:420px;background:#fff;border:1px solid #ccc;border-radius:10px;margin-bottom:8px;flex-direction:column;box-shadow:0 4px 20px #0003";
  var log = document.createElement("div");
  log.style.cssText = "flex:1;overflow:auto;padding:8px";
  var form = document.createElement("form");
  form.style.cssText = "display:flex;gap:4px;padding:8px;border-top:1px solid #ddd";
  var input = document.createElement("input");
  input.placeholder = "Ask a question";
  input.style.cssText = "flex:1;padding:6px;border:1px solid #ccc;border-radius:6px";
  var send = document.createElement("button");
  send.textContent = "Send";
  send.style.cssText = "padding:6px 10px;border:0;border-radius:6px;background:#2f6fed;color:#fff;cursor:pointer";
  var bubble = document.createElement("button");
  bubble.textContent = "Chat";
  bubble.style.cssText = "float:right;padding:12px 18px;border:0;border-radius:24px;background:#2f6fed;color:#fff;cursor:pointer;font-size:14px";
  function say(who, text) {
    var p = document.createElement("div");
    p.style.cssText = "margin:4px 0;padding:6px 8px;border-radius:8px;background:" + (who ? "#eef3fe" : "#f3f3f3");
    p.textContent = text;
    log.append(p);
    log.scrollTop = log.scrollHeight;
    return p;
  }
  bubble.onclick = function () { panel.style.display = panel.style.display === "flex" ? "none" : "flex"; };
  form.onsubmit = function (e) {
    e.preventDefault();
    var q = input.value.trim();
    if (!q) return;
    input.value = "";
    say(1, q);
    fetch(base + "ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q, session_id: sid }) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var p = say(0, d.answer);
        if (d.citations && d.citations.length) {
          var s = document.createElement("div");
          s.style.cssText = "font-size:12px;color:#666;margin-top:4px";
          s.textContent = "Sources: " + d.citations.map(function (c) { return c.source; }).join(", ");
          p.append(s);
        }
      })
      .catch(function () { say(0, "Sorry, the chat is unavailable right now."); });
  };
  form.append(input, send);
  panel.append(log, form);
  box.append(panel, bubble);
  document.body.append(box);
})();
"""


@router.get("/{kb}/widget.js")
def widget(kb: str):
    return Response(WIDGET, media_type="application/javascript")


def seed(conn) -> None:
    if conn.execute("SELECT 1 FROM docs_kbs WHERE name='brightside'").fetchone():
        return
    add_doc(conn, "brightside", "services.md", """# Brightside Home Services
We are a fictional home-services company offering plumbing repairs, electrical work, house cleaning and gutter cleaning.

## Pricing
Plumbing repairs usually cost $120 to $350 depending on the job. Electrical work is billed at $95 per hour with a one hour minimum. A standard house clean costs $140 to $260 depending on size. Gutter cleaning costs $90 to $180 for a typical home. Every quote is free and written.
""")
    add_doc(conn, "brightside", "booking.md", """# Booking rules
Book online or by phone at least 24 hours ahead. Same-day emergency plumbing is available for an extra $75 call-out fee. We confirm every booking by text message. Cancel at least 24 hours before your visit to avoid a $40 cancellation fee. We accept card and bank transfer, and payment is due when the job is finished.

## Service area
We serve Riverton, Oakfield and Pinehurst, and everything within 25 kilometres of the Riverton depot. We do not travel outside this area.
""")
    add_doc(conn, "brightside", "faq.csv", """question,answer
Are your technicians insured?,Yes. All technicians are background checked and covered by public liability insurance.
Do you offer a warranty?,Repairs carry a 90 day warranty on parts and labour.
Do I need to be home during the visit?,An adult must be present at the start of the visit; after that you may leave us to work.
""")
