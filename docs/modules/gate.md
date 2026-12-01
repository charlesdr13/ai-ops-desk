# gate: approvals and MCP

Every write tool pauses as a row in `pending_actions`. The Approvals page (`/gate.html`) lists them with pretty-printed args, who asked and when. Approve runs the tool; reject asks for a reason. Approved actions whose tool has an undo get a Roll back button. The audit log (newest first) shows every event. The page polls every 3 seconds.

## API (`/api/gate`)

- `GET /pending`, `GET /approved`: actions (args decoded, `undo` says whether rollback is possible)
- `POST /{id}/approve`, `POST /{id}/reject` (body `{"reason": "..."}`), `POST /{id}/rollback`
- `GET /audit`, `GET /tools`
- Wrong state or missing undo returns 409 with the message.

## MCP server

`uv run opsdesk-mcp` serves every registered tool over stdio. Read tools run at once. Write tools return `{"status": "paused", "action_id": N}` and wait on the Approvals page. Each tool lists `readOnlyHint` and `_meta.write`.

Claude Code:

```sh
claude mcp add opsdesk -- uv run --directory /path/to/ai-ops-desk opsdesk-mcp
```

Claude Desktop (`claude_desktop_config.json`):

```json
{"mcpServers": {"opsdesk": {"command": "uv", "args": ["run", "--directory", "/path/to/ai-ops-desk", "opsdesk-mcp"]}}}
```

Set `OPSDESK_DB` in the same config (`"env"`) if the web app uses a non-default database file.
