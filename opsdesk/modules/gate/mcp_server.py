"""MCP server (stdio) exposing every registered tool. Write tools only create a pending action."""
import json

import anyio
import mcp.types as t
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from pydantic import ValidationError

from opsdesk import tools
from opsdesk.db import migrate
from opsdesk.registry import load_modules


async def list_tools(ctx=None, params=None) -> t.ListToolsResult:
    return t.ListToolsResult(tools=[
        t.Tool(name=x["name"], description=x["description"], inputSchema=x["schema"],
               annotations=t.ToolAnnotations(read_only_hint=not x["write"]), _meta={"write": x["write"]})
        for x in tools.list_tools()
    ])


async def call_tool(ctx, params: t.CallToolRequestParams) -> t.CallToolResult:
    try:
        out, err = tools.call_tool(params.name, params.arguments or {}, actor="mcp"), False
    except (tools.ToolError, ValidationError) as e:
        out, err = {"error": str(e)}, True
    return t.CallToolResult(content=[t.TextContent(type="text", text=json.dumps(out))], isError=err)


server = Server("opsdesk", on_list_tools=list_tools, on_call_tool=call_tool)


async def _serve():
    async with stdio_server() as (r, w):
        await server.run(r, w, server.create_initialization_options())


def main() -> None:
    from opsdesk.config import load_env

    load_env()
    load_modules()  # importing the modules registers their tools
    migrate()
    anyio.run(_serve)
