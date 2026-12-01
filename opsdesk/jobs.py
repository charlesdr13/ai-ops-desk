import json
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from opsdesk.db import connect, now

BACKOFF_S = 5  # retry n waits BACKOFF_S * 2**(n-1) seconds
_handlers: dict[str, Callable[[dict], None]] = {}


def handler(kind: str):
    def register(fn):
        _handlers[kind] = fn
        return fn

    return register


def enqueue(kind: str, payload: dict, run_at: str | None = None) -> int:
    """run_at uses the db.now() format (ISO-8601 UTC, seconds)."""
    cur = connect().execute(
        "INSERT INTO jobs (kind, payload, run_at, created_at) VALUES (?,?,?,?)",
        (kind, json.dumps(payload), run_at or now(), now()),
    )
    return cur.lastrowid


def _claim(conn):
    # one UPDATE...RETURNING so two workers can never claim the same row
    return conn.execute(
        "UPDATE jobs SET status='running', attempts=attempts+1 WHERE id = ("
        " SELECT id FROM jobs WHERE status='queued' AND run_at <= ? ORDER BY run_at, id LIMIT 1)"
        " RETURNING *",
        (now(),),
    ).fetchone()


def run_pending(limit: int = 20) -> int:
    conn = connect()
    ran = 0
    while ran < limit and (job := _claim(conn)):
        ran += 1
        try:
            if job["kind"] not in _handlers:
                raise LookupError(f"no handler for job kind {job['kind']!r}")
            _handlers[job["kind"]](json.loads(job["payload"]))
            conn.execute("UPDATE jobs SET status='done', error=NULL WHERE id=?", (job["id"],))
        except Exception as e:
            if job["attempts"] >= job["max_attempts"]:
                conn.execute("UPDATE jobs SET status='failed', error=? WHERE id=?", (str(e), job["id"]))
            else:
                wait = BACKOFF_S * 2 ** (job["attempts"] - 1)
                retry_at = (datetime.now(UTC) + timedelta(seconds=wait)).isoformat(timespec="seconds")
                conn.execute(
                    "UPDATE jobs SET status='queued', error=?, run_at=? WHERE id=?",
                    (str(e), retry_at, job["id"]),
                )
    return ran


def worker(interval: float = 2.0) -> None:
    while True:
        if not run_pending():
            time.sleep(interval)
