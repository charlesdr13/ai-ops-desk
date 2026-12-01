"""Tool registry. Read tools run at once; write tools wait in pending_actions for a human."""
import json
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel

from opsdesk import visitor
from opsdesk.db import connect, now


class ToolError(Exception):
    pass


@dataclass
class Tool:
    name: str
    description: str
    params: type[BaseModel]
    write: bool
    undo: Callable[[dict], object] | None
    fn: Callable[[BaseModel], dict]


_tools: dict[str, Tool] = {}


def tool(name: str, description: str, params: type[BaseModel], write: bool = False, undo=None):
    """Decorated fn takes the validated params model and returns a JSON-able dict.
    undo(result) receives that dict later, to reverse an approved write."""

    def register(fn):
        _tools[name] = Tool(name, description, params, write, undo, fn)
        return fn

    return register


def _audit(conn, action_id, event, actor, detail=None):
    conn.execute(
        "INSERT INTO audit_log (action_id, event, actor, detail, created_at) VALUES (?,?,?,?,?)",
        (action_id, event, actor, json.dumps(detail), now()),
    )


def call_tool(name: str, args: dict, actor: str, ref: str | None = None) -> dict:
    if name not in _tools:
        raise ToolError(f"unknown tool {name!r}")
    t = _tools[name]
    parsed = t.params.model_validate(args)  # bad args fail before anything is stored
    if not t.write:
        return {"status": "ok", "result": t.fn(parsed)}
    conn = connect()
    cur = conn.execute(
        "INSERT INTO pending_actions (tool, args, actor, created_at, ref) VALUES (?,?,?,?,?)",
        (name, parsed.model_dump_json(), actor, now(), ref),
    )
    _audit(conn, cur.lastrowid, "requested", actor, {"tool": name})
    return {"status": "paused", "action_id": cur.lastrowid}


def _load(conn, action_id: int, expect: str):
    row = conn.execute("SELECT * FROM pending_actions WHERE id=?", (action_id,)).fetchone()
    if row is None:
        raise ToolError(f"no action {action_id}")
    if row["status"] != expect:
        raise ToolError(f"action {action_id} is {row['status']}, expected {expect}")
    return row


def _claim(conn, action_id: int, old: str, new: str) -> None:
    if not conn.execute("UPDATE pending_actions SET status=? WHERE id=? AND status=?", (new, action_id, old)).rowcount:
        raise ToolError(f"action {action_id} is no longer {old}")


def approve(action_id: int, approver: str) -> dict:
    conn = connect()
    row = _load(conn, action_id, "pending")
    t = _tools[row["tool"]]  # before the claim, so an unknown tool leaves the action pending
    _claim(conn, action_id, "pending", "running")  # a concurrent approve loses here and never runs the tool
    tok = visitor.acting_ref.set(row["ref"])
    try:
        result = t.fn(t.params.model_validate_json(row["args"]))
    except Exception as e:
        conn.execute(
            "UPDATE pending_actions SET status='failed', error=?, decided_by=?, decided_at=? WHERE id=?",
            (str(e), approver, now(), action_id),
        )
        _audit(conn, action_id, "failed", approver, {"error": str(e)})
        return {"status": "failed", "error": str(e)}
    finally:
        visitor.acting_ref.reset(tok)
    conn.execute(
        "UPDATE pending_actions SET status='approved', result=?, decided_by=?, decided_at=? WHERE id=?",
        (json.dumps(result), approver, now(), action_id),
    )
    _audit(conn, action_id, "approved", approver, {"result": result})
    return {"status": "approved", "result": result}


def reject(action_id: int, approver: str, reason: str = "") -> dict:
    conn = connect()
    _load(conn, action_id, "pending")
    _claim(conn, action_id, "pending", "rejected")
    conn.execute(
        "UPDATE pending_actions SET reason=?, decided_by=?, decided_at=? WHERE id=?",
        (reason, approver, now(), action_id),
    )
    _audit(conn, action_id, "rejected", approver, {"reason": reason})
    return {"status": "rejected"}


def rollback(action_id: int, approver: str) -> dict:
    conn = connect()
    row = _load(conn, action_id, "approved")
    t = _tools[row["tool"]]
    if t.undo is None:
        raise ToolError(f"tool {t.name!r} has no undo")
    _claim(conn, action_id, "approved", "rolled_back")
    try:
        t.undo(json.loads(row["result"]))
    except Exception:
        conn.execute("UPDATE pending_actions SET status='approved' WHERE id=?", (action_id,))
        raise
    _audit(conn, action_id, "rolled_back", approver)
    return {"status": "rolled_back"}


def list_tools() -> list[dict]:
    return [
        {"name": t.name, "description": t.description, "schema": t.params.model_json_schema(), "write": t.write}
        for t in _tools.values()
    ]
