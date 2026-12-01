from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from opsdesk.config import settings
from opsdesk.db import migrate
from opsdesk.registry import load_modules

WEB = Path(__file__).parent / "web"
MAX_DEMO_BODY = 1_000_000


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_):
        migrate()
        yield

    app = FastAPI(title="AI ops desk", lifespan=lifespan)

    @app.middleware("http")
    async def demo_body_limit(request: Request, call_next):
        # the server reads exactly Content-Length bytes, so the declared length bounds the body;
        # a chunked body has no declared length, and no length header at all means no body
        if settings.PUBLIC_DEMO and request.method in ("POST", "PUT", "PATCH"):
            n = request.headers.get("content-length")
            if "transfer-encoding" in request.headers or (n is not None and (not n.isdigit() or int(n) > MAX_DEMO_BODY)):
                return JSONResponse({"detail": "public demo: request body over 1 MB or without a length"}, 413)
        return await call_next(request)

    nav = []
    for name, mod in load_modules():
        app.include_router(mod.router, prefix=f"/api/{name}")
        nav.append(mod.NAV)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/modules")
    def modules():
        return nav

    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")  # last: it catches everything
    return app


app = create_app()
