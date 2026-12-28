import json
import textwrap

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

import opsdesk.modules
from opsdesk import jobs, llm, outbox, tools
from opsdesk.db import connect, migrate


class Answer(BaseModel):
    text: str


def rows(sql, *args):
    return connect().execute(sql, args).fetchall()


# --- llm ---

def test_mock_json_and_text_are_logged():
    out = llm.complete_json("s", "u", Answer, lambda: {"text": "hi"}, "t")
    assert out == Answer(text="hi")
    assert llm.complete_text("s", "u", lambda: "plain", "t") == "plain"
    assert [r["provider"] for r in rows("SELECT provider FROM llm_calls")] == ["mock", "mock"]


def _openrouter(monkeypatch, replies):
    """Point the OpenRouter provider at a fake transport that serves `replies` in order."""
    seen = []

    def serve(request):
        seen.append(json.loads(request.content))
        status, content = replies[len(seen) - 1]
        body = {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}
        return httpx.Response(status, json=body)

    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setattr(llm, "transport", httpx.MockTransport(serve))
    monkeypatch.setattr(llm, "_sleep", lambda s: None)
    return seen


def test_openrouter_retries_bad_json_with_feedback(monkeypatch):
    seen = _openrouter(monkeypatch, [(200, "not json"), (429, ""), (200, '{"text": "ok"}')])
    assert llm.complete_json("s", "u", Answer, dict, "t") == Answer(text="ok")
    assert len(seen) == 3
    assert "invalid" in seen[1]["messages"][-1]["content"]  # validation error fed back
    calls = rows("SELECT ok, tokens_in FROM llm_calls ORDER BY id")
    assert [c["ok"] for c in calls] == [0, 0, 1]
    assert calls[2]["tokens_in"] == 3


def test_openrouter_gives_up_after_three(monkeypatch):
    _openrouter(monkeypatch, [(200, "x")] * 3)
    with pytest.raises(llm.LLMError):
        llm.complete_json("s", "u", Answer, dict, "t")


def test_daily_cap(monkeypatch):
    seen = _openrouter(monkeypatch, [(200, '{"text": "ok"}')] * 5)
    monkeypatch.setenv("LLM_DAILY_CALL_CAP", "2")
    llm.complete_json("s", "u", Answer, dict, "t")
    llm.complete_json("s", "u", Answer, dict, "t")
    with pytest.raises(llm.LLMCapReached):
        llm.complete_json("s", "u", Answer, dict, "t")
    assert len(seen) == 2


def test_opengateway_logs_cost_latency_and_retries_empty(monkeypatch):
    seen = _openrouter(monkeypatch, [(200, ""), (200, '{"text": "ok"}')])
    monkeypatch.setenv("LLM_PROVIDER", "opengateway")
    monkeypatch.setenv("OPENGATEWAY_API_KEY", "og-test-key")
    urls, serve = [], llm.transport.handler

    def check(request):
        urls.append((str(request.url), request.headers["authorization"]))
        return serve(request)
    monkeypatch.setattr(llm, "transport", httpx.MockTransport(check))
    tok = llm.ref.set("ticket:9")
    try:
        assert llm.complete_json("s", "u", Answer, dict, "t") == Answer(text="ok")
    finally:
        llm.ref.reset(tok)
    assert urls == [(llm.URLS["opengateway"], "Bearer og-test-key")] * 2 and seen[0]["model"] == "deepseek/deepseek-v4.1-flash-ultrafast"
    c = rows("SELECT * FROM llm_calls ORDER BY id")
    assert [x["ok"] for x in c] == [0, 1] and c[0]["error"] == "empty reply"
    assert c[1]["provider"] == "opengateway" and c[1]["ref"] == "ticket:9" and c[1]["latency_ms"] >= 0
    assert c[1]["cost_usd"] == pytest.approx(3 * llm.PRICE_IN + 2 * llm.PRICE_OUT)  # no usage.cost: list price


def test_cost_is_estimated_when_usage_is_missing(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "opengateway")
    monkeypatch.setenv("OPENGATEWAY_API_KEY", "k")
    monkeypatch.setattr(llm, "transport", httpx.MockTransport(
        lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "x" * 400}}]})))
    llm.complete_text("s", "u" * 4000, lambda: "", "t")
    assert rows("SELECT cost_usd FROM llm_calls")[0]["cost_usd"] == pytest.approx(1000 * llm.PRICE_IN + 100 * llm.PRICE_OUT, rel=0.01)


def test_usd_cap_stops_real_calls(monkeypatch):
    seen = _openrouter(monkeypatch, [(200, '{"text": "ok"}')] * 3)
    monkeypatch.setenv("LLM_DAILY_USD_CAP", "0.10")
    connect().execute("INSERT INTO llm_calls (provider, ok, cost_usd, created_at) VALUES ('opengateway', 0, 0.1, ?)",
                      (llm.now(),))  # failed tries are billed too
    with pytest.raises(llm.LLMCapReached, match="budget"):
        llm.complete_json("s", "u", Answer, dict, "t")
    assert seen == []


def test_http_error_never_carries_the_key(monkeypatch):
    _openrouter(monkeypatch, [(401, "")])
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-secret-value")
    with pytest.raises(llm.LLMError) as e:
        llm.complete_json("s", "u", Answer, dict, "t")
    assert "sk-secret" not in str(e.value) and "sk-secret" not in str(rows("SELECT error FROM llm_calls")[0][0])


def test_migrate_adds_new_llm_columns_to_old_db():
    conn = connect()
    conn.execute("DROP TABLE llm_calls")
    conn.execute("CREATE TABLE llm_calls (id INTEGER PRIMARY KEY, purpose TEXT, provider TEXT, model TEXT,"
                 " tokens_in INTEGER, tokens_out INTEGER, ok INTEGER, error TEXT, created_at TEXT)")
    migrate()
    assert {"latency_ms", "cost_usd", "ref"} <= {r["name"] for r in conn.execute("PRAGMA table_info(llm_calls)")}


# --- jobs ---

def test_job_fails_twice_then_succeeds(monkeypatch):
    monkeypatch.setattr(jobs, "BACKOFF_S", 0)
    attempts = []

    @jobs.handler("t.flaky")
    def flaky(payload):
        attempts.append(payload["n"])
        if len(attempts) < 3:
            raise RuntimeError("boom")

    job_id = jobs.enqueue("t.flaky", {"n": 1})
    for _ in range(3):
        jobs.run_pending()
    job = rows("SELECT * FROM jobs WHERE id=?", job_id)[0]
    assert (job["status"], job["attempts"]) == ("done", 3)


def test_job_ends_failed_with_error(monkeypatch):
    monkeypatch.setattr(jobs, "BACKOFF_S", 0)

    @jobs.handler("t.bad")
    def bad(payload):
        raise RuntimeError("always")

    job_id = jobs.enqueue("t.bad", {})
    assert jobs.run_pending() == 3  # zero backoff: all three attempts in one pass
    assert jobs.run_pending() == 0
    job = rows("SELECT * FROM jobs WHERE id=?", job_id)[0]
    assert (job["status"], job["error"], job["attempts"]) == ("failed", "always", 3)


def test_future_job_is_not_claimed():
    jobs.enqueue("t.later", {}, run_at="2999-01-01T00:00:00+00:00")
    assert jobs.run_pending() == 0


# --- tools ---

class Note(BaseModel):
    text: str


def test_write_tool_pauses_then_approve_then_rollback():
    undone = []

    @tools.tool("t.add_note", "Add a note", Note, write=True, undo=undone.append)
    def add_note(a):
        return {"id": 7, "text": a.text}

    paused = tools.call_tool("t.add_note", {"text": "hello"}, "agent")
    assert paused["status"] == "paused"
    aid = paused["action_id"]
    assert not undone  # nothing ran yet
    assert tools.approve(aid, "alice") == {"status": "approved", "result": {"id": 7, "text": "hello"}}
    tools.rollback(aid, "alice")
    assert undone == [{"id": 7, "text": "hello"}]
    events = [r["event"] for r in rows("SELECT event FROM audit_log WHERE action_id=? ORDER BY id", aid)]
    assert events == ["requested", "approved", "rolled_back"]


def test_reject_and_rollback_without_undo():
    @tools.tool("t.nodo", "No undo", Note, write=True)
    def nodo(a):
        return {}

    a = tools.call_tool("t.nodo", {"text": "x"}, "agent")["action_id"]
    b = tools.call_tool("t.nodo", {"text": "y"}, "agent")["action_id"]
    tools.reject(a, "bob", "no")
    with pytest.raises(tools.ToolError):
        tools.approve(a, "bob")  # already decided
    tools.approve(b, "bob")
    with pytest.raises(tools.ToolError, match="no undo"):
        tools.rollback(b, "bob")


def test_read_tool_runs_at_once_and_is_listed():
    @tools.tool("t.read", "Read", Note)
    def read(a):
        return {"echo": a.text}

    assert tools.call_tool("t.read", {"text": "x"}, "agent") == {"status": "ok", "result": {"echo": "x"}}
    listed = {t["name"]: t for t in tools.list_tools()}
    assert listed["t.read"]["write"] is False
    assert "text" in listed["t.read"]["schema"]["properties"]


# --- outbox ---

def test_outbox_stays_logged_without_config():
    ids = [outbox.send(c, "someone", "subj", "body", ref="r") for c in ("email", "sms", "telegram")]
    assert [r["status"] for r in rows("SELECT status FROM outbox ORDER BY id")] == ["logged"] * 3
    assert len(ids) == 3


def test_telegram_error_never_stores_the_bot_token(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "SECRET123")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1")
    monkeypatch.setattr(httpx, "post", lambda url, **k: httpx.Response(401, request=httpx.Request("POST", url)))
    oid = outbox.send("telegram", "", "s", "b")
    row = rows("SELECT status, error FROM outbox WHERE id=?", oid)[0]
    assert row["status"] == "error" and "SECRET123" not in row["error"]


def test_concurrent_approve_runs_the_tool_once():
    import threading
    import time

    ran = []

    @tools.tool("t.slow", "Slow", Note, write=True)
    def slow(a):
        time.sleep(0.3)
        ran.append(1)
        return {}

    aid = tools.call_tool("t.slow", {"text": "x"}, "u")["action_id"]
    errs = []

    def go():
        try:
            tools.approve(aid, "web")
        except tools.ToolError as e:
            errs.append(e)

    ts = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(ran) == 1 and len(errs) == 1


def test_env_file_fills_settings_but_real_env_wins(tmp_path, monkeypatch):
    from opsdesk.config import load_env, settings

    (tmp_path / ".env").write_text("# c\n\nREPORT_EMAIL_TO=boss@x.example\nSMTP_USER=fromfile\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("REPORT_EMAIL_TO", "x")
    monkeypatch.delenv("REPORT_EMAIL_TO")
    monkeypatch.setenv("SMTP_USER", "real")
    load_env()
    assert settings.REPORT_EMAIL_TO == "boss@x.example" and settings.SMTP_USER == "real"


# --- app ---

def test_modules_endpoint_lists_discovered_module(tmp_path, monkeypatch):
    pkg = tmp_path / "zz_testmod"
    pkg.mkdir()
    (pkg / "__init__.py").write_text(textwrap.dedent('''
        from fastapi import APIRouter
        router = APIRouter()
        NAV = {"title": "Test", "page": "zz_testmod.html"}
        SCHEMA = "CREATE TABLE IF NOT EXISTS zz_things (id INTEGER PRIMARY KEY);"

        @router.get("/ping")
        def ping():
            return {"pong": True}
    '''))
    # discovery reads the package path, so adding a temp dir keeps opsdesk/modules clean
    monkeypatch.setattr(opsdesk.modules, "__path__", [*opsdesk.modules.__path__, str(tmp_path)])
    from opsdesk.app import create_app

    client = TestClient(create_app())
    assert {"title": "Test", "page": "zz_testmod.html"} in client.get("/api/modules").json()
    assert client.get("/api/zz_testmod/ping").json() == {"pong": True}
    assert client.get("/api/health").json() == {"ok": True}
    migrate()
    assert rows("SELECT name FROM sqlite_master WHERE name='zz_things'")
    assert "AI ops desk" in client.get("/app.html").text


def _anthropic(monkeypatch, replies):
    """Point the Anthropic provider at a fake transport; replies are (status, text) or (status, text, stop_reason)."""
    seen = []

    def serve(request):
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        assert request.headers["x-api-key"] == "ant-test-key"
        seen.append(json.loads(request.content))
        status, text, *stop = replies[len(seen) - 1]
        if status != 200:
            return httpx.Response(status, json={"type": "error", "error": {"type": "api_error", "message": "no"}})
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": text}] if text else [], "stop_reason": stop[0] if stop else "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 12, "output_tokens": 3}})

    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-test-key")
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    monkeypatch.setattr(llm, "transport", httpx.MockTransport(serve))
    monkeypatch.setattr(llm, "_sleep", lambda s: None)
    return seen


def test_anthropic_success_is_priced_logged_and_in_stats(monkeypatch):
    from opsdesk.app import create_app

    seen = _anthropic(monkeypatch, [(200, '{"text": "ok"}')])
    assert llm.complete_json("sys prompt", "u", Answer, dict, "t") == Answer(text="ok")
    assert seen[0]["model"] == "claude-haiku-5-5" and seen[0]["max_tokens"] == 2000
    assert seen[0]["thinking"] == {"type": "disabled"}
    assert seen[0]["system"].startswith("sys prompt") and seen[0]["messages"] == [{"role": "user", "content": "u"}]
    c = rows("SELECT * FROM llm_calls")[0]
    assert (c["provider"], c["model"], c["ok"], c["tokens_in"], c["tokens_out"]) == (
        "anthropic", "claude-haiku-5-5", 1, 12, 3)
    assert c["latency_ms"] >= 0 and c["cost_usd"] == pytest.approx(2.7e-6)  # 12 * $0.10/M + 3 * $0.50/M
    stats = TestClient(create_app()).get("/api/llm/stats").json()
    assert (stats["provider"], stats["model"], stats["calls_today"]) == ("anthropic", "claude-haiku-5-5", 1)


@pytest.mark.parametrize("status", [429, 529])
def test_anthropic_retries_429_and_5xx(monkeypatch, status):
    seen = _anthropic(monkeypatch, [(status, ""), (200, "hi")])
    assert llm.complete_text("s", "u", lambda: "", "t") == "hi"
    assert len(seen) == 2 and [r["ok"] for r in rows("SELECT ok FROM llm_calls ORDER BY id")] == [0, 1]


def test_anthropic_gives_up_on_connection_errors(monkeypatch):
    _anthropic(monkeypatch, [])
    tries = []

    def down(request):
        tries.append(1)
        raise httpx.ConnectError("down", request=request)
    monkeypatch.setattr(llm, "transport", httpx.MockTransport(down))
    with pytest.raises(llm.LLMError, match="gave up"):
        llm.complete_text("s", "u", lambda: "", "t")
    assert len(tries) == llm.MAX_TRIES == len(rows("SELECT 1 FROM llm_calls"))


def test_anthropic_402_is_not_retried(monkeypatch):
    seen = _anthropic(monkeypatch, [(402, "")])
    with pytest.raises(llm.LLMError, match="^anthropic said HTTP 402$"):
        llm.complete_text("s", "u", lambda: "", "t")
    assert len(seen) == 1 and rows("SELECT error FROM llm_calls")[0]["error"] == "HTTP 402"


def test_anthropic_bad_json_gets_corrective_follow_up(monkeypatch):
    seen = _anthropic(monkeypatch, [(200, "not json"), (200, '{"text": "ok"}')])
    assert llm.complete_json("s", "u", Answer, dict, "t") == Answer(text="ok")
    assert [m["role"] for m in seen[1]["messages"]] == ["user", "assistant", "user"]
    assert "invalid" in seen[1]["messages"][-1]["content"]


@pytest.mark.parametrize("bad", [(200, "", "end_turn"), (200, "I can't help", "refusal")])
def test_anthropic_refusal_or_no_text_is_not_success(monkeypatch, bad):
    seen = _anthropic(monkeypatch, [bad, (200, "hi")])
    assert llm.complete_text("s", "u", lambda: "", "t") == "hi"
    calls = rows("SELECT ok, cost_usd FROM llm_calls ORDER BY id")
    assert [c["ok"] for c in calls] == [0, 1] and calls[0]["cost_usd"] > 0
    assert all(m["content"] for m in seen[1]["messages"])  # the API rejects empty turns


def test_anthropic_calls_count_toward_the_usd_cap(monkeypatch):
    seen = _anthropic(monkeypatch, [(200, "hi")] * 2)
    monkeypatch.setenv("LLM_DAILY_USD_CAP", "0.000002")
    llm.complete_text("s", "u", lambda: "", "t")
    with pytest.raises(llm.LLMCapReached, match="budget"):
        llm.complete_text("s", "u", lambda: "", "t")
    assert len(seen) == 1


def test_anthropic_missing_key_fails_fast_without_calls(monkeypatch):
    seen = _anthropic(monkeypatch, [(200, "{}")])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")  # must be ignored once a key is set
    with pytest.raises(llm.LLMError, match="ANTHROPIC_API_KEY is not set"):
        llm.complete_text("sys", "hi", lambda: "", "test")
    assert seen == []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-test-key")
    assert llm.complete_text("sys", "hi", lambda: "", "test") == "{}"  # serve() asserts the api.anthropic.com URL
