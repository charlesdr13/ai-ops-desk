import argparse

from opsdesk.config import load_env
from opsdesk.db import connect, migrate
from opsdesk.registry import load_modules


def _each_module(hook: str, *args):
    for name, mod in load_modules():
        if fn := getattr(mod, hook, None):
            print(f"{hook}: {name}")
            fn(*args)


def _worker(tick_every: float = 30.0) -> None:
    import time
    import traceback

    from opsdesk import jobs

    last_tick = 0.0
    while True:
        if time.monotonic() - last_tick >= tick_every:
            last_tick = time.monotonic()
            for name, mod in load_modules():
                if fn := getattr(mod, "tick", None):
                    try:
                        fn()
                    except Exception:  # one module's scheduler failing must not stop the others
                        traceback.print_exc()
        if not jobs.run_pending():
            time.sleep(2.0)


def main() -> None:
    p = argparse.ArgumentParser(prog="opsdesk")
    p.add_argument("cmd", choices=["serve", "worker", "migrate", "seed", "tick"])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    load_env()  # only the CLI reads .env, so tests and imports never pick it up
    if a.cmd == "serve":
        import uvicorn

        uvicorn.run("opsdesk.app:app", host=a.host, port=a.port)
        return
    migrate()
    if a.cmd == "worker":
        _worker()
    elif a.cmd == "seed":
        _each_module("seed", connect())
    elif a.cmd == "tick":
        _each_module("tick")
