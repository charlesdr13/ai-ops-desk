"""Approval screen: paused write actions wait here for approve / reject, with audit log and rollback."""
import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from opsdesk import tools
from opsdesk.config import settings
from opsdesk.db import connect

NAV = {"title": "Approvals", "page": "gate.html"}
SCHEMA = ""  # reads core's pending_actions and audit_log
router = APIRouter()
APPROVER = "web"


class Reason(BaseModel):
    reason: str = ""


# Public demo: an action raised by a desk ticket shows only to that ticket's visitor (or to all, for a shipped sample).
# Fails closed: a desk action with no ticket link, or a link to a ticket that is gone, stays hidden.
HIDDEN = """SELECT a.id FROM pending_actions a LEFT JOIN tickets t ON a.ref = 'ticket:' || t.id
  WHERE (a.ref LIKE 'ticket:%' AND NOT COALESCE((t.source = 'seed' AND t.owner IS NULL) OR t.owner = :v, 0))
     OR (a.ref IS NULL AND a.actor LIKE 'desk:%')"""


def _who(request: Request) -> dict | None:
    return {"v": getattr(request.state, "visitor", None) or ""} if settings.PUBLIC_DEMO else None


def _hidden(request: Request) -> set[int]:
    v = _who(request)
    return {r[0] for r in connect().execute(HIDDEN, v)} if v else set()


def _guard(request: Request, action_id: int) -> None:
    if action_id in _hidden(request):
        raise HTTPException(404, "no such action")


def _actions(request: Request, status: str) -> list[dict]:
    hide = _hidden(request)
    rows = connect().execute("SELECT * FROM pending_actions WHERE status=? ORDER BY id DESC", (status,)).fetchall()
    return [
        {**r, "args": json.loads(r["args"]), "result": json.loads(r["result"]) if r["result"] else None,
         "undo": getattr(tools._tools.get(r["tool"]), "undo", None) is not None}
        for r in map(dict, rows) if r["id"] not in hide
    ]


def _do(fn, *args):
    try:
        return fn(*args)
    except tools.ToolError as e:
        raise HTTPException(409, str(e))


@router.get("/pending")
def pending(request: Request):
    return _actions(request, "pending")


@router.get("/approved")
def approved(request: Request):
    return _actions(request, "approved")


@router.post("/{action_id}/approve")
def approve(action_id: int, request: Request):
    _guard(request, action_id)
    return _do(tools.approve, action_id, APPROVER)


@router.post("/{action_id}/reject")
def reject(action_id: int, request: Request, body: Reason = Reason()):
    _guard(request, action_id)
    return _do(tools.reject, action_id, APPROVER, body.reason)


@router.post("/{action_id}/rollback")
def rollback(action_id: int, request: Request):
    _guard(request, action_id)
    return _do(tools.rollback, action_id, APPROVER)


@router.get("/audit")
def audit(request: Request, limit: int = 100):
    v = _who(request)
    where = f" WHERE action_id IS NULL OR action_id NOT IN ({HIDDEN})" if v else ""
    rows = connect().execute(f"SELECT * FROM audit_log{where} ORDER BY id DESC LIMIT :n", {**(v or {}), "n": limit}).fetchall()
    return [{**r, "detail": json.loads(r["detail"]) if r["detail"] else None} for r in map(dict, rows)]


@router.get("/tools")
def list_tools():
    return tools.list_tools()
