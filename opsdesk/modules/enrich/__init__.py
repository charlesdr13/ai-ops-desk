"""Lead enrichment: CSV of domains in; website, mail provider, AI summary and ICP fit out."""
import csv
import html
import io
import json
import re

import dns.exception
import dns.resolver
import httpx
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from opsdesk import jobs, visitor
from opsdesk.config import settings
from opsdesk.db import connect, now
from opsdesk.llm import complete_json
from opsdesk.tools import tool

NAV = {"title": "Lead research", "page": "enrich.html"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS enrich_batches (
    id INTEGER PRIMARY KEY, name TEXT, icp TEXT, created_at TEXT, owner TEXT);
CREATE TABLE IF NOT EXISTS enrich_rows (
    id INTEGER PRIMARY KEY, batch_id INTEGER NOT NULL REFERENCES enrich_batches(id),
    domain TEXT NOT NULL, company TEXT,
    status TEXT NOT NULL DEFAULT 'queued',  -- queued | done | failed
    attempts INTEGER NOT NULL DEFAULT 0, error TEXT,
    fetch_status INTEGER, mail_provider TEXT,  -- google | microsoft | other | none
    company_name TEXT, industry TEXT, summary TEXT, services TEXT,  -- services: JSON list
    fit_score INTEGER, fit_reason TEXT, updated_at TEXT, owner TEXT);
CREATE INDEX IF NOT EXISTS enrich_rows_batch ON enrich_rows (batch_id);
CREATE INDEX IF NOT EXISTS enrich_rows_domain ON enrich_rows (domain);
"""
OWNED = ("enrich_batches", "enrich_rows")

MAX_ROWS = 500
MAX_TEXT = 6000
MAX_ATTEMPTS = 3  # matches jobs' default max_attempts
COLUMNS = ["domain", "company_name", "industry", "summary", "services", "mail_provider",
           "fit_score", "fit_reason", "fetch_status", "status", "error"]


def fetch_page(domain: str) -> tuple[int, str]:
    if settings.PUBLIC_DEMO:  # strangers must not make the server request addresses they pick
        return 200, f"<title>{html.escape(domain)}</title><p>Public demo: live page fetching is off. Run it locally to fetch {html.escape(domain)}.</p>"
    r = httpx.get(f"https://{domain}", timeout=10, follow_redirects=True)
    return r.status_code, r.text


def resolve_mx(domain: str) -> list[str]:
    try:
        return [str(a.exchange).rstrip(".").lower() for a in dns.resolver.resolve(domain, "MX", lifetime=10)]
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN):
        return []


fetcher = fetch_page  # tests monkeypatch these two
resolver = resolve_mx


def mail_provider(hosts: list[str]) -> str:
    if not hosts:
        return "none"
    if any(h.endswith(("google.com", "googlemail.com")) for h in hosts):
        return "google"
    if any(h.endswith(("outlook.com", "microsoft.com")) for h in hosts):
        return "microsoft"
    return "other"


def visible_text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>|<!--.*?-->", " ", page)
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    return re.sub(r"\s+", " ", text).strip()[:MAX_TEXT]


class Enrichment(BaseModel):
    company_name: str
    industry: str
    summary: str
    services: list[str]
    fit_score: int  # 0-100
    fit_reason: str


INDUSTRIES = {
    "software": ("software", "saas", "platform", "api", "cloud"),
    "logistics": ("freight", "shipping", "logistics", "warehouse"),
    "construction": ("construction", "roofing", "plumbing", "contractor", "renovation"),
    "healthcare": ("clinic", "dental", "health", "patient"),
    "food": ("bakery", "restaurant", "catering", "coffee"),
}


def _mock(name: str, text: str, icp: str) -> dict:
    low = text.lower()
    industry = next((k for k, ws in INDUSTRIES.items() if any(w in low for w in ws)), "general business")
    words = {w for w in re.findall(r"[a-z]{4,}", icp.lower())}
    hits = sorted(w for w in words if w in low)
    score = round(100 * len(hits) / len(words)) if words else 0
    return {
        "company_name": name, "industry": industry,
        "summary": text[:200] or "No readable page content.",
        "services": [w for ws in INDUSTRIES.values() for w in ws if w in low][:4],
        "fit_score": score,
        "fit_reason": f"Matches your ideal customer: {', '.join(hits)}" if hits else "Nothing on the page matches your ideal customer.",
    }


def enrich(domain: str, company: str, icp: str) -> dict:
    status, page = fetcher(domain)
    provider = mail_provider(resolver(domain))
    text = visible_text(page)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    name = company or (html.unescape(title.group(1)).split("|")[0].split(" - ")[0].strip() if title else domain)
    out = complete_json(
        "Extract company facts from the website text and score fit against the ideal customer (0-100). Write fit_reason in plain words for a small-business owner; say \"your ideal customer\", never \"ICP\".",
        f"Domain: {domain}\nKnown name: {name}\nIdeal customer: {icp}\n\nWebsite text:\n{text}",
        Enrichment, lambda: _mock(name, text, icp), "enrich.row",
    )
    return {**out.model_dump(), "fit_score": max(0, min(100, out.fit_score)),
            "fetch_status": status, "mail_provider": provider}


@jobs.handler("enrich.row")
def run_row(payload: dict) -> None:
    conn = connect()
    row = conn.execute(
        "SELECT r.*, b.icp FROM enrich_rows r JOIN enrich_batches b ON b.id = r.batch_id WHERE r.id=?",
        (payload["row_id"],),
    ).fetchone()
    if row is None or row["status"] == "done":  # resume: never pay twice
        return
    try:
        r = enrich(row["domain"], row["company"] or "", row["icp"] or "")
    except Exception as e:
        failed = row["attempts"] + 1 >= MAX_ATTEMPTS
        conn.execute(
            "UPDATE enrich_rows SET attempts=attempts+1, status=?, error=?, updated_at=? WHERE id=?",
            ("failed" if failed else "queued", str(e), now(), row["id"]),
        )
        raise  # the job queue retries with backoff
    conn.execute(
        "UPDATE enrich_rows SET status='done', error=NULL, attempts=attempts+1, fetch_status=?, mail_provider=?,"
        " company_name=?, industry=?, summary=?, services=?, fit_score=?, fit_reason=?, updated_at=? WHERE id=?",
        (r["fetch_status"], r["mail_provider"], r["company_name"], r["industry"], r["summary"],
         json.dumps(r["services"]), r["fit_score"], r["fit_reason"], now(), row["id"]),
    )


def _enqueue(conn, batch_id: int) -> int:
    todo = conn.execute(
        "SELECT id FROM enrich_rows WHERE batch_id=? AND status != 'done'", (batch_id,)
    ).fetchall()
    conn.execute("UPDATE enrich_rows SET status='queued', attempts=0, error=NULL"
                 " WHERE batch_id=? AND status != 'done'", (batch_id,))
    for r in todo:
        jobs.enqueue("enrich.row", {"row_id": r["id"]})
    return len(todo)


def _domain(raw: str) -> str:
    return re.sub(r"^https?://|/.*$", "", raw.strip().lower())


router = APIRouter()


@router.post("/batches")
async def create_batch(request: Request, file: UploadFile = File(...), icp: str = Form(""), name: str = Form("")):
    reader = csv.DictReader(io.StringIO((await file.read()).decode("utf-8-sig", errors="replace")))
    if "domain" not in (reader.fieldnames or []):
        raise HTTPException(400, "CSV needs a 'domain' column")
    items = [(_domain(r["domain"] or ""), (r.get("company") or "").strip()) for r in reader]
    items = [i for i in items if i[0]]
    if not items or len(items) > MAX_ROWS:
        raise HTTPException(400, f"CSV needs 1 to {MAX_ROWS} rows with a domain")
    conn = connect()
    v = visitor.of(request)
    bid = conn.execute("INSERT INTO enrich_batches (name, icp, created_at, owner) VALUES (?,?,?,?)",
                       (name or file.filename, icp, now(), v)).lastrowid
    conn.executemany("INSERT INTO enrich_rows (batch_id, domain, company, owner) VALUES (?,?,?,?)",
                     [(bid, d, c, v) for d, c in items])
    return {"id": bid, "rows": _enqueue(conn, bid)}


@router.post("/batches/{batch_id}/run")
def rerun(batch_id: int, request: Request):
    conn = connect()
    _batch(conn, request, batch_id)
    return {"id": batch_id, "queued": _enqueue(conn, batch_id)}  # done rows are skipped


def _batch(conn, request: Request, batch_id: int):
    b = conn.execute("SELECT * FROM enrich_batches WHERE id=?", (batch_id,)).fetchone()
    if b is None or not visitor.sees(request, b["owner"]):
        raise HTTPException(404, "no such batch")
    return b


@router.get("/batches")
def list_batches(request: Request):
    cond, args = visitor.where(request, "b.owner")
    return [dict(r) for r in connect().execute(
        "SELECT b.id, b.name, b.icp, b.created_at, COUNT(r.id) total,"
        " COALESCE(SUM(r.status='done'),0) done, COALESCE(SUM(r.status='failed'),0) failed"
        f" FROM enrich_batches b LEFT JOIN enrich_rows r ON r.batch_id=b.id WHERE {cond} GROUP BY b.id ORDER BY b.id DESC", args)]


def _rows(batch_id: int) -> list[dict]:
    rows = connect().execute(
        "SELECT * FROM enrich_rows WHERE batch_id=? ORDER BY fit_score DESC NULLS LAST, id", (batch_id,)).fetchall()
    return [{**dict(r), "services": json.loads(r["services"] or "[]")} for r in rows]


@router.get("/batches/{batch_id}.csv")  # before the plain route so ".csv" is not read as the id
def export(batch_id: int, request: Request):
    _batch(connect(), request, batch_id)
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(COLUMNS)
    for r in _rows(batch_id):
        r["services"] = "; ".join(r["services"])
        # a leading = + - @ would run as a formula in a spreadsheet
        w.writerow([("'" + v if isinstance(v, str) and v and v[0] in "=+-@" else v) for v in (r[c] for c in COLUMNS)])
    return Response(out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="enrich-{batch_id}.csv"'})


@router.get("/batches/{batch_id}")
def get_batch(batch_id: int, request: Request):
    b = _batch(connect(), request, batch_id)
    return {**dict(b), "rows": _rows(batch_id)}


class Lookup(BaseModel):
    domain: str


@tool("enrich.lookup", "Stored enrichment result for a domain (company, industry, mail provider, fit score).", Lookup)
def lookup(a: Lookup) -> dict:
    cond, args = visitor.where(None)  # an agent has no visitor: samples only in public demo
    r = connect().execute(
        f"SELECT * FROM enrich_rows WHERE domain=? AND status='done' AND {cond} ORDER BY id DESC LIMIT 1", (_domain(a.domain), *args)
    ).fetchone()
    if r is None:
        return {"found": False}
    keys = ["domain", "company_name", "industry", "summary", "mail_provider", "fit_score", "fit_reason"]
    return {"found": True, **{k: r[k] for k in keys}, "services": json.loads(r["services"] or "[]")}


DEMO = [  # fictional
    ("northwind-freight.example", "Northwind Freight", "logistics", "google", ["freight", "warehousing"], 85),
    ("brightline-software.example", "Brightline Software", "software", "microsoft", ["saas", "api"], 70),
    ("copperkettle-bakery.example", "Copper Kettle Bakery", "food", "other", ["catering", "coffee"], 20),
    ("harborview-dental.example", "Harborview Dental", "healthcare", "google", ["dental", "clinic"], 35),
    ("ridgeline-roofing.example", "Ridgeline Roofing", "construction", "none", ["roofing", "renovation"], 55),
    ("lumen-analytics.example", "Lumen Analytics", "software", "google", ["cloud", "platform"], 90),
    ("tidewater-shipping.example", "Tidewater Shipping", "logistics", "microsoft", ["shipping", "logistics"], 75),
    ("fernhill-plumbing.example", "Fernhill Plumbing", "construction", "other", ["plumbing", "contractor"], 40),
]


def seed(conn) -> None:
    if conn.execute("SELECT 1 FROM enrich_batches WHERE name IN ('Demo batch', 'Sample lead list')").fetchone():  # old name: a database seeded before the rename
        return
    bid = conn.execute("INSERT INTO enrich_batches (name, icp, created_at) VALUES (?,?,?)",
                       ("Sample lead list", "software and logistics companies that need workflow automation", now())).lastrowid
    for domain, name, industry, mx, services, score in DEMO:
        conn.execute(
            "INSERT INTO enrich_rows (batch_id, domain, company, status, attempts, fetch_status, mail_provider,"
            " company_name, industry, summary, services, fit_score, fit_reason, updated_at)"
            " VALUES (?,?,?,'done',1,200,?,?,?,?,?,?,?,?)",
            (bid, domain, name, mx, name, industry, f"{name} is a fictional {industry} company.",
             json.dumps(services), score, f"Scores {score} out of 100 for the ideal customer above.", now()),
        )
