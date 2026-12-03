import hmac
import re
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from opsdesk import llm
from opsdesk.config import settings
from opsdesk.db import connect, migrate, now
from opsdesk.registry import load_modules

WEB = Path(__file__).parent / "web"
MAX_DEMO_BODY = 1_000_000
DEMO_WRITES, DEMO_WINDOW_S = 30, 600  # per client IP, so one visitor cannot spend the day's AI budget
DEMO_IPS_KEPT = 10_000
VISITOR_COOKIE = "opsdesk_vid"
VISITOR_ID = re.compile(r"[A-Za-z0-9_-]{16,32}")  # what token_urlsafe(16) makes: 22 chars


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_):
        migrate()
        yield

    app = FastAPI(title="AI ops desk", lifespan=lifespan)
    # shortcut: in-memory, so it is per process and resets on restart; fine for one replica, use redis past that
    hits: dict[str, deque] = defaultdict(deque)

    @app.middleware("http")
    async def demo_rate_limit(request: Request, call_next):
        if settings.PUBLIC_DEMO and request.method in ("POST", "PUT", "PATCH"):
            # behind the Cloudflare tunnel the socket address is the tunnel, so trust Cloudflare's header
            ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
            # a front proxy shows up as one address for everyone, so it names the visitor; only trusted with the shared secret
            if settings.PROXY_SECRET and hmac.compare_digest(request.headers.get("x-proxy-secret", ""), settings.PROXY_SECRET):
                ip = request.headers.get("x-visitor-ip") or ip
            # shortcut: a caller that reaches the app without Cloudflare can fake this header; the daily dollar cap is the hard bound
            t = time.monotonic()
            if len(hits) > DEMO_IPS_KEPT:  # faked addresses must not grow memory forever; drop only idle visitors
                for k in [k for k, v in hits.items() if not v or t - v[-1] > DEMO_WINDOW_S]:
                    del hits[k]
            q = hits[ip]
            while q and t - q[0] > DEMO_WINDOW_S:
                q.popleft()
            if len(q) >= DEMO_WRITES:
                return JSONResponse({"detail": "public demo: too many requests from you, try again in a few minutes"}, 429)
            q.append(t)
        return await call_next(request)

    @app.middleware("http")
    async def demo_body_limit(request: Request, call_next):
        # the server reads exactly Content-Length bytes, so the declared length bounds the body;
        # a chunked body has no declared length, and no length header at all means no body
        if settings.PUBLIC_DEMO and request.method in ("POST", "PUT", "PATCH"):
            n = request.headers.get("content-length")
            if "transfer-encoding" in request.headers or (n is not None and (not n.isdigit() or int(n) > MAX_DEMO_BODY)):
                return JSONResponse({"detail": "public demo: request body over 1 MB or without a length"}, 413)
        return await call_next(request)

    @app.middleware("http")
    async def demo_visitor(request: Request, call_next):
        # an unguessable per-browser id; handlers use it to keep one visitor's tickets and approvals from another
        if not settings.PUBLIC_DEMO:
            return await call_next(request)
        vid = request.cookies.get(VISITOR_COOKIE, "")
        fresh = not VISITOR_ID.fullmatch(vid)
        if fresh:  # absent or malformed
            vid = secrets.token_urlsafe(16)
        request.state.visitor = vid
        resp = await call_next(request)
        if request.url.path.startswith("/api/"):  # per-visitor answers: a CDN must never hand one to someone else (it caches .csv)
            resp.headers["cache-control"] = "private, no-store"
        else:  # pages, scripts, styles: without this the CDN keeps old .js/.css for hours after a deploy
            resp.headers.setdefault("cache-control", "no-cache")  # revalidate by etag every time
        if fresh:
            resp.set_cookie(VISITOR_COOKIE, vid, max_age=30 * 86400, httponly=True, samesite="lax", secure=True)
        return resp

    nav = []
    for name, mod in load_modules():
        app.include_router(mod.router, prefix=f"/api/{name}")
        nav.append(mod.NAV)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/llm/stats")
    def llm_stats():
        rows = connect().execute(
            "SELECT ok, tokens_in, tokens_out, latency_ms, cost_usd FROM llm_calls"
            " WHERE provider != 'mock' AND created_at LIKE ?", (now()[:10] + "%",)).fetchall()
        ms = sorted(r["latency_ms"] for r in rows if r["ok"] and r["latency_ms"] is not None)
        # cost and tokens count failed tries too: they were billed, and the cap counts them
        return {"provider": settings.LLM_PROVIDER, "model": llm.model_name(), "calls_today": sum(r["ok"] for r in rows),
                "tokens_today": sum((r["tokens_in"] or 0) + (r["tokens_out"] or 0) for r in rows),
                "cost_today_usd": round(sum(r["cost_usd"] or 0 for r in rows), 6),
                "p50_latency_ms": ms[len(ms) // 2] if ms else None, "daily_cap_usd": settings.LLM_DAILY_USD_CAP}

    @app.get("/api/modules")
    def modules():
        return nav

    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")  # last: it catches everything
    return app


app = create_app()
