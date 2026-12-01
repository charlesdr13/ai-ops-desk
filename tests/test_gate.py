import asyncio
import json

import mcp.types as t
from fastapi.testclient import TestClient
from pydantic import BaseModel

from opsdesk import tools
from opsdesk.app import create_app
from opsdesk.modules.gate import mcp_server

done = []


class Args(BaseModel):
    name: str


@tools.tool("gate_add", "add a thing", Args, write=True, undo=lambda r: done.append(("undo", r["name"])))
def _add(a: Args):
    done.append(("add", a.name))
    return {"name": a.name}


@tools.tool("gate_nodo", "write without undo", Args, write=True)
def _nodo(a: Args):
    return {"name": a.name}


@tools.tool("gate_peek", "read", Args)
def _peek(a: Args):
    return {"seen": a.name}


def test_approve_then_rollback_through_api():
    done.clear()
    c = TestClient(create_app())
    aid = tools.call_tool("gate_add", {"name": "x"}, actor="mcp")["action_id"]
    p = c.get("/api/gate/pending").json()
    assert [(r["id"], r["args"], r["actor"]) for r in p] == [(aid, {"name": "x"}, "mcp")]
    assert c.post(f"/api/gate/{aid}/approve").json() == {"status": "approved", "result": {"name": "x"}}
    assert done == [("add", "x")]
    assert c.post(f"/api/gate/{aid}/approve").status_code == 409  # already decided
    assert c.get("/api/gate/approved").json()[0]["undo"] is True
    assert c.post(f"/api/gate/{aid}/rollback").json() == {"status": "rolled_back"}
    assert done[-1] == ("undo", "x")
    assert [e["event"] for e in c.get("/api/gate/audit").json()] == ["rolled_back", "approved", "requested"]


def test_reject_records_reason():
    c = TestClient(create_app())
    aid = tools.call_tool("gate_add", {"name": "y"}, actor="mcp")["action_id"]
    assert c.post(f"/api/gate/{aid}/reject", json={"reason": "no"}).json() == {"status": "rejected"}
    assert c.get("/api/gate/audit").json()[0]["detail"] == {"reason": "no"}
    assert c.get("/api/gate/pending").json() == []


def test_rollback_refused_without_undo():
    c = TestClient(create_app())
    aid = tools.call_tool("gate_nodo", {"name": "z"}, actor="mcp")["action_id"]
    c.post(f"/api/gate/{aid}/approve")
    assert c.get("/api/gate/approved").json()[0]["undo"] is False
    r = c.post(f"/api/gate/{aid}/rollback")
    assert r.status_code == 409 and "no undo" in r.json()["detail"]


def test_mcp_lists_write_flags_and_pauses_writes():
    listed = {x.name: x for x in asyncio.run(mcp_server.list_tools()).tools}
    assert listed["gate_add"].annotations.read_only_hint is False and listed["gate_add"].meta == {"write": True}
    assert listed["gate_peek"].annotations.read_only_hint is True

    def call(name, args):
        r = asyncio.run(mcp_server.call_tool(None, t.CallToolRequestParams(name=name, arguments=args)))
        return json.loads(r.content[0].text), r.is_error

    out, err = call("gate_add", {"name": "m"})
    assert out["status"] == "paused" and not err
    assert call("gate_peek", {"name": "q"}) == ({"status": "ok", "result": {"seen": "q"}}, False)
    assert call("gate_add", {})[1] is True and call("nope", {})[1] is True
    assert TestClient(create_app()).get("/api/gate/pending").json()[0]["actor"] == "mcp"
