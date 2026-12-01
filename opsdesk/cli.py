import argparse

from opsdesk.config import load_env
from opsdesk.db import connect, migrate
from opsdesk.registry import load_modules


def _each_module(hook: str, *args):
    for name, mod in load_modules():
        if fn := getattr(mod, hook, None):
            print(f"{hook}: {name}")
            fn(*args)


DEMO_RESET_S = 6 * 3600


def reset_demo() -> None:
    """Wipe every table and re-seed, so nothing a public visitor leaves survives.
    llm_calls stays: it is the spend ledger the daily budget is counted from."""
    conn = connect()
    conn.execute("PRAGMA foreign_keys=OFF")  # delete in any order
    for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name != 'llm_calls'").fetchall():
        conn.execute(f'DELETE FROM "{t}"')
    conn.execute("UPDATE llm_calls SET ref = NULL WHERE ref LIKE 'ticket:%'")  # ticket ids restart after the wipe; old calls must not attach to new tickets
    conn.execute("PRAGMA foreign_keys=ON")
    _each_module("seed", conn)


def _worker(tick_every: float = 30.0) -> None:
    import time
    import traceback

    from opsdesk import jobs

    from opsdesk.config import settings

    last_tick = 0.0
    last_reset = None
    while True:
        if settings.PUBLIC_DEMO and (last_reset is None or time.monotonic() - last_reset >= DEMO_RESET_S):
            last_reset = time.monotonic()
            try:
                reset_demo()
            except Exception:  # a failed reset must not stop the jobs; the next one is due in 6 hours
                traceback.print_exc()
        if time.monotonic() - last_tick >= tick_every:
            last_tick = time.monotonic()
            for name, mod in load_modules():
                if fn := getattr(mod, "tick", None):
                    try:
                        fn()
                    except Exception:  # one module's scheduler failing must not stop the others
                        traceback.print_exc()
        if not jobs.run_pending():
            time.sleep(0.25)  # a new desk request should start within a blink; an idle poll is one cheap query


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
