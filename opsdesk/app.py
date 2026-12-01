from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from opsdesk.db import migrate
from opsdesk.registry import load_modules

WEB = Path(__file__).parent / "web"


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(_):
        migrate()
        yield

    app = FastAPI(title="AI ops desk", lifespan=lifespan)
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
