# Docs bot

A chatbot that answers only from a business's own documents and FAQs, cites the chunks it used, and hands unanswered questions to a human.

## How it works

1. Knowledge bases (`docs_kbs`) hold documents. Upload `.md`, `.txt`, pasted text, or an FAQ `.csv` with `question,answer` columns (one chunk per row).
2. Text is split into chunks of about 800 characters with 100 characters of overlap (`docs_chunks`).
3. Retrieval is pure-Python BM25 over a KB's chunks. The index is built in memory on first use, cached per process and dropped when a document is uploaded or the KB is deleted.
4. `ask` sends the top 3 chunks (score above `MIN_SCORE`) to `complete_json` as an `Answer` (`answer`, `citations`, `confident`). Citations are filtered to the chunks actually shown to the model.
5. No chunk above the threshold, the model not confident, or no valid citation: the bot says it does not know and inserts a `handoffs` row (status `open`).
6. History is kept per `session_id` in `docs_messages`; the last 6 messages go into the prompt.
7. The mock LLM quotes the best chunk's most relevant sentence and cites that chunk, so the demo works offline.

## API (`/api/docs_bot`)

| Route | Purpose |
|---|---|
| `GET /kbs`, `POST /kbs {name}` | list (with chunk counts) and create |
| `DELETE /{kb}` | delete a KB and its chunks and history |
| `POST /{kb}/docs {name, text}` | add a document; a `.csv` name is read as an FAQ |
| `POST /{kb}/ask {question, session_id}` | `{answer, confident, citations: [{id, source, text}], handoff_id}` |
| `GET /{kb}/history?session_id=` | the session's messages |
| `GET /handoffs` | open handoffs, newest first |
| `GET /{kb}/widget.js` | the embeddable chat bubble |

The ask endpoint sends `Access-Control-Allow-Origin: *` so the widget works on another site.

## Embed

```html
<script src="http://127.0.0.1:8000/api/docs_bot/brightside/widget.js"></script>
```

The script is self-contained (inline styles, no dependencies) and posts to the ask endpoint next to it.

## Desk tool

`docs_bot.ask {kb, question}` is a read tool. It returns the same result but writes no history and no handoff.

## Seed

`uv run opsdesk seed` creates the `brightside` KB (a fictional home-services company: services, pricing, booking rules, service area, FAQ).

## Limits

The index cache is per process. Words are matched after crude plural stripping, with no real stemmer.
