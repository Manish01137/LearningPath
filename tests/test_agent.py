"""Offline tests: real MCP connections to the built-in server, fake LLM."""

import asyncio
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from utils import (  # noqa: E402
    MCPToolbox, ModelTurn, ServerSpec, ToolCall, _clean_schema, remote_spec, run_agent,
)


class FakeModel:
    """Plays the LLM: plans, saves, then answers. Checks it sees real tool results."""

    def __init__(self):
        self.round = 0
        self.seen_results = []

    def start(self, system_prompt, user_prompt, tools):
        assert "learning goal" in user_prompt.lower()
        self.tools = tools

    async def next_turn(self):
        self.round += 1
        if self.round == 1:
            return ModelTurn("", [ToolCall("learning__build_study_schedule",
                                           {"topics": ["Variables", "Loops", "Functions"], "days": 3})])
        if self.round == 2:
            return ModelTurn("", [ToolCall("learning__save_learning_path",
                                           {"title": "Python Basics Test", "markdown": "# Python Basics Test\n"})])
        return ModelTurn("# Python Basics Test\nDay 1: Variables", [])

    def add_tool_results(self, results):
        self.seen_results.extend(results)


def test_local_server_tools_listed():
    async def go():
        async with MCPToolbox([ServerSpec(name="learning", local=True)]) as box:
            return set(box.tools), box.errors
    tools, errors = asyncio.run(go())
    assert not errors
    assert {"learning__build_study_schedule", "learning__estimate_topic_hours",
            "learning__save_learning_path"} <= tools


def test_agent_loop_with_fake_model(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNING_PATH_OUTPUT_DIR", str(tmp_path))
    model = FakeModel()
    result = asyncio.run(run_agent("Learn Python basics in 3 days",
                                   [ServerSpec(name="learning", local=True)], model, "local save"))
    assert result.learning_path.startswith("# Python Basics Test")
    assert [e["tool"] for e in result.tool_log] == ["learning__build_study_schedule",
                                                     "learning__save_learning_path"]
    schedule = _payload(result.tool_log[0]["result"])
    assert schedule["total_days"] == 3 and len(schedule["schedule"]) == 3
    assert (tmp_path / "python-basics-test.md").exists()


def test_bad_remote_url_does_not_crash_others():
    async def go():
        specs = [remote_spec("youtube", "http://127.0.0.1:9/mcp"), ServerSpec(name="learning", local=True)]
        async with MCPToolbox(specs) as box:
            return box.errors, set(box.tools)
    errors, tools = asyncio.run(go())
    assert "youtube" in errors
    assert "learning__save_learning_path" in tools


def _payload(result):
    return result.get("structured") or json.loads(result["text"])


def _free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def test_http_mode_server():
    port = _free_port()
    proc = subprocess.Popen([sys.executable, str(ROOT / "learning_tools_server.py"), "--http", "--port", str(port)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close(); break
            except OSError:
                time.sleep(0.2)

        async def go():
            async with MCPToolbox([remote_spec("planner", f"http://127.0.0.1:{port}/mcp")]) as box:
                assert not box.errors, box.errors
                return await box.call("planner__estimate_topic_hours", {"topics": ["SQL joins"], "level": "beginner"})
        out = asyncio.run(go())
        assert _payload(out)["estimates"][0]["topic"] == "SQL joins"
    finally:
        proc.terminate(); proc.wait(timeout=10)


def test_composio_header_only_for_composio_hosts():
    assert remote_spec("y", "https://backend.composio.dev/v3/mcp/x/mcp?user_id=1", "k").headers == {"x-api-key": "k"}
    assert remote_spec("y", "https://connect.composio.dev/mcp", "k").headers["x-consumer-api-key"] == "k"
    assert remote_spec("y", "https://evil-composio.dev.example.com/mcp", "k").headers == {}


def test_gemini_declarations_build_from_real_schemas():
    from google.genai import types

    async def go():
        async with MCPToolbox([ServerSpec(name="learning", local=True)]) as box:
            return box.tools
    tools = asyncio.run(go())
    decls = [types.FunctionDeclaration(name=n, description=r.description,
                                       parameters_json_schema=_clean_schema(r.input_schema))
             for n, r in tools.items()]
    assert len(decls) == 3


def test_gemini_model_builds_request_without_network():
    from utils import GeminiModel, ToolRef
    model = GeminiModel(api_key="dummy-key-for-test", model="gemini-3.5-flash-lite")
    tools = {"learning__estimate_topic_hours": ToolRef("learning", "estimate_topic_hours", "Estimate hours",
                                                       {"type": "object", "properties": {"topics": {"type": "array", "items": {"type": "string"}}}})}
    model.start("system", "My learning goal: SQL", tools)
    assert model._config.tools[0].function_declarations[0].name == "learning__estimate_topic_hours"
    model.add_tool_results([(ToolCall("learning__estimate_topic_hours", {}, "id1"), {"text": "ok"})])
    assert len(model._contents) == 2


def test_streamlit_ui_validates_inputs():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception
    at.button[0].click().run()
    warnings = " ".join(w.value for w in at.warning)
    assert "Gemini API key" in warnings and "learning goal" in warnings


def test_connect_composio_gets_only_consumer_header():
    from utils import remote_spec

    spec = remote_spec("youtube", "https://connect.composio.dev/mcp", "abc")
    assert spec.headers == {"x-consumer-api-key": "abc"}
    old = remote_spec("youtube", "https://backend.composio.dev/v3/mcp/x", "abc")
    assert old.headers == {"x-api-key": "abc"}


def test_same_url_connects_once_as_composio():
    from utils import ServerSpec, merge_same_url, remote_spec

    specs = [
        remote_spec("youtube", "https://connect.composio.dev/mcp", "k"),
        remote_spec("drive", "https://connect.composio.dev/mcp", "k"),
        ServerSpec(name="learning", local=True),
    ]
    merged = merge_same_url(specs)
    assert [s.name for s in merged] == ["composio", "learning"]
    assert specs[0].name == "youtube"  # inputs are not changed


def test_http_error_is_unwrapped_from_exception_group():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from utils import MCPToolbox, ServerSpec

    class Deny(BaseHTTPRequestHandler):
        def do_POST(self):
            self.send_response(401)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error":"invalid consumer key"}')

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Deny)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/mcp"

    async def go():
        async with MCPToolbox([ServerSpec(name="youtube", url=url)]) as box:
            return box.errors

    try:
        errors = asyncio.run(go())
    finally:
        srv.shutdown()
    msg = errors["youtube"]
    assert "ExceptionGroup" not in msg
    assert "401" in msg or "invalid consumer key" in msg, msg


def test_gemini_retries_busy_errors_then_succeeds():
    from google.genai import errors, types

    from utils import GeminiModel

    model = GeminiModel(api_key="dummy-key-for-test", model="gemini-3.5-flash-lite", retry_delays=(0, 0, 0))
    model.start("system", "goal", {})
    calls = {"n": 0}
    ok = types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=[types.Part(text="done")]))]
    )

    async def fake_generate(**kwargs):
        calls["n"] += 1
        if calls["n"] < 3:
            raise errors.ServerError(503, {"error": {"code": 503, "message": "high demand", "status": "UNAVAILABLE"}})
        return ok

    model.client.aio.models.generate_content = fake_generate
    events = []
    model.on_event = events.append
    turn = asyncio.run(model.next_turn())
    assert turn.text == "done"
    assert calls["n"] == 3
    assert [e["type"] for e in events] == ["retry", "retry"]


def test_gemini_gives_up_after_retries_and_skips_client_errors():
    from google.genai import errors

    from utils import GeminiModel

    model = GeminiModel(api_key="dummy-key-for-test", model="m", retry_delays=(0, 0))
    model.start("system", "goal", {})
    calls = {"n": 0}

    async def always_busy(**kwargs):
        calls["n"] += 1
        raise errors.ServerError(503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}})

    model.client.aio.models.generate_content = always_busy
    with pytest.raises(errors.ServerError):
        asyncio.run(model.next_turn())
    assert calls["n"] == 3  # first try + 2 retries

    calls["n"] = 0

    async def bad_request(**kwargs):
        calls["n"] += 1
        raise errors.ClientError(400, {"error": {"code": 400, "message": "bad", "status": "INVALID_ARGUMENT"}})

    model.client.aio.models.generate_content = bad_request
    with pytest.raises(errors.ClientError):
        asyncio.run(model.next_turn())
    assert calls["n"] == 1  # no retry for a bad request


def test_composio_search_result_is_compacted():
    from utils import _result_to_dict

    raw = {
        "successful": True,
        "data": {
            "results": [{"index": 1, "use_case": "search youtube", "primary_tool_slugs": ["YOUTUBE_SEARCH_YOU_TUBE"],
                         "related_tool_slugs": ["YOUTUBE_LIST_CAPTION_TRACK"]}],
            "tool_schemas": {"YOUTUBE_SEARCH_YOU_TUBE": {"input_schema": {"properties": {"q": {"type": "string"}}}},
                             "OTHER": {"big": "x" * 50000}},
            "toolkit_connection_statuses": [{"toolkit": "youtube", "has_active_connection": True}],
            "session": {"id": "sess-1"},
        },
    }

    class R:
        is_error = False
        structured_content = None
        content = [type("B", (), {"text": json.dumps(raw)})()]

    out = _result_to_dict(R(), "COMPOSIO_SEARCH_TOOLS")
    c = out["compact"]
    assert c["session_id"] == "sess-1"
    assert c["results"][0]["primary_tool_slugs"] == ["YOUTUBE_SEARCH_YOU_TUBE"]
    assert "OTHER" not in c["tool_schemas"]
    assert c["connections"]["youtube"]["has_active_connection"] is True
    assert "COMPOSIO_MULTI_EXECUTE_TOOL" in c["next"]


class StopsEarlyModel:
    """Searches, then tries to stop. After the nudge it fetches videos and saves."""

    def __init__(self):
        self.round = 0
        self.nudges = []

    def start(self, system_prompt, user_prompt, tools):
        self.tools = tools

    def add_user_message(self, text):
        self.nudges.append(text)

    async def next_turn(self):
        self.round += 1
        if self.round == 1:
            return ModelTurn("I will now search.", [])  # stops early, nothing done
        if self.round == 2:
            return ModelTurn("", [ToolCall("learning__save_learning_path",
                                           {"title": "Py", "markdown": "# Py\nVideo: https://youtube.com/watch?v=x"})])
        return ModelTurn("# Py\nDone", [])

    def add_tool_results(self, results):
        pass


def test_agent_nudges_model_that_stops_before_saving(tmp_path, monkeypatch):
    monkeypatch.setenv("LEARNING_PATH_OUTPUT_DIR", str(tmp_path))
    model = StopsEarlyModel()
    events = []
    result = asyncio.run(run_agent("learn python", [ServerSpec(name="learning", local=True)], model,
                                   "save_learning_path", on_event=events.append))
    assert len(model.nudges) == 1
    assert "save" in model.nudges[0]
    assert result.learning_path.startswith("# Py")
    assert any(e["type"] == "nudge" for e in events)


def test_progress_counts_composio_youtube_and_drive_execution():
    from utils import Progress, ToolRef

    tools = {"composio__COMPOSIO_MULTI_EXECUTE_TOOL": ToolRef("composio", "COMPOSIO_MULTI_EXECUTE_TOOL", "", {})}
    p = Progress(tools)
    assert p.missing() == ["find real YouTube videos with the YouTube tool",
                           "save the finished learning path with the storage tool"]
    ref = tools["composio__COMPOSIO_MULTI_EXECUTE_TOOL"]
    p.record(ref, {"tools": [{"tool_slug": "YOUTUBE_SEARCH_YOU_TUBE", "arguments": {"q": "python"}}]},
             {"text": '{"successful": true}'})
    assert p.videos and not p.saved
    p.record(ref, {"tools": [{"tool_slug": "GOOGLEDRIVE_CREATE_FILE_FROM_TEXT", "arguments": {}}]},
             {"text": '{"successful": false, "error": "not connected"}'})
    assert not p.saved  # a failed save does not count
    p.record(ref, {"tools": [{"tool_slug": "GOOGLEDRIVE_CREATE_FILE_FROM_TEXT", "arguments": {}}]},
             {"text": '{"successful": true}'})
    assert p.saved and p.missing() == []
