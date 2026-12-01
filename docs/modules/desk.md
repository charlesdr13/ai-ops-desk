# Desk

Request in, router picks an agent, the agent works through tools, writes wait for a human.

- `POST /api/desk/requests {text, source}` creates a ticket and queues `desk.route`. Router (`complete_json`, `Route`) picks `ops`, `copy`, `research` or `support`; `desk.run` then lets the agent take up to 4 steps (`{thought, tool_calls, final}`). Agents may call any registered tool.
- A paused write puts the ticket in `waiting_approval` and queues `desk.check` a few seconds ahead. It reads the `pending_actions` row: approved resumes the run with the tool result, rejected fails the ticket with the reason, pending re-queues the check with a growing delay. No `tick()` is needed.
- Tools: `desk.search_tickets` (read), `desk.create_note` (write, undo deletes the note).
- Every step lands in `ticket_events` and shows on the ticket page (`desk.html`, board polls every 2s).
- `POST /api/desk/telegram` turns a Telegram message update into a request; it replies only if `TELEGRAM_BOT_TOKEN` is set.
- Mock LLM: keywords route (refund/broken -> support, research/compare -> research, write/email -> copy, else ops); "note", "log" or "remember" makes ops call `desk.create_note`.
- `GET /api/desk/tickets`, `GET /api/desk/tickets/{id}` (with events).
