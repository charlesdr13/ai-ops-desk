"""Approval screen: paused write actions wait here for approve / reject, with audit log and rollback."""
import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from opsdesk import tools
from opsdesk.db import connect

NAV = {"title": "Approvals", "page": "gate.html"}
SCHEMA = ""  # reads core's pending_actions and audit_log
router = APIRouter()
APPROVER = "web"


class Reason(BaseModel):
    reason: str = ""


def _actions(status: str) -> list[dict]:
    rows = connect().execute("SELECT * FROM pending_actions WHERE status=? ORDER BY id DESC", (status,)).fetchall()
    return [
        {**r, "args": json.loads(r["args"]), "result": json.loads(r["result"]) if r["result"] else None,
         "undo": getattr(tools._tools.get(r["tool"]), "undo", None) is not None}
        for r in map(dict, rows)
    ]


def _do(fn, *args):
    try:
        return fn(*args)
    except tools.ToolError as e:
        raise HTTPException(409, str(e))


@router.get("/pending")
def pending():
    return _actions("pending")


@router.get("/approved")
def approved():
    return _actions("approved")


@router.post("/{action_id}/approve")
def approve(action_id: int):
    return _do(tools.approve, action_id, APPROVER)


@router.post("/{action_id}/reject")
def reject(action_id: int, body: Reason = Reason()):
    return _do(tools.reject, action_id, APPROVER, body.reason)


@router.post("/{action_id}/rollback")
def rollback(action_id: int):
    return _do(tools.rollback, action_id, APPROVER)


@router.get("/audit")
def audit(limit: int = 100):
    rows = connect().execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [{**r, "detail": json.loads(r["detail"]) if r["detail"] else None} for r in map(dict, rows)]


@router.get("/tools")
def list_tools():
    return tools.list_tools()
