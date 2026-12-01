import argparse

from opsdesk.db import connect, migrate
from opsdesk.registry import load_modules


def _each_module(hook: str, *args):
    for name, mod in load_modules():
        if fn := getattr(mod, hook, None):
            print(f"{hook}: {name}")
            fn(*args)


def main() -> None:
    p = argparse.ArgumentParser(prog="opsdesk")
    p.add_argument("cmd", choices=["serve", "worker", "migrate", "seed", "tick"])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    if a.cmd == "serve":
        import uvicorn

        uvicorn.run("opsdesk.app:app", host=a.host, port=a.port)
        return
    migrate()
    if a.cmd == "worker":
        from opsdesk import jobs

        jobs.worker()
    elif a.cmd == "seed":
        _each_module("seed", connect())
    elif a.cmd == "tick":
        _each_module("tick")
