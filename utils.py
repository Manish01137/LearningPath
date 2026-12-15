"""Core logic: connect to MCP servers and run a Gemini tool-calling agent.

Flow:
    goal  ->  Gemini  ->  (calls MCP tools: YouTube, Drive/Notion, learning-tools)
          ->  Gemini reads the tool results  ->  final learning path (Markdown)
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import sys
from contextlib import AsyncExitStack
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import httpx2
from mcp import Client, StdioServerParameters
from mcp.client.streamable_http import streamable_http_client

from prompt import COMPOSIO_HINT, SYSTEM_PROMPT, build_user_prompt

EventCallback = Callable[[dict], None]

LOCAL_SERVER_SCRIPT = Path(__file__).parent / "learning_tools_server.py"


# --------------------------------------------------------------------------- #
# MCP side
# --------------------------------------------------------------------------- #
@dataclass
class ServerSpec:
    """One MCP server the agent can use."""

    name: str                      # short label, e.g. "youtube"
    url: str | None = None         # remote Streamable HTTP URL
    local: bool = False            # True = launch learning_tools_server.py over stdio
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class ToolRef:
    server: str
    tool_name: str
    description: str
    input_schema: dict


def _gemini_safe_name(name: str) -> str:
    """Gemini function names: letters, digits, _ . - ; max 64; must not start with a digit."""
    safe = re.sub(r"[^a-zA-Z0-9_.-]", "_", name)
    if not re.match(r"[a-zA-Z_]", safe):
        safe = "t_" + safe
    return safe[:64]


def remote_spec(name: str, url: str, composio_api_key: str = "") -> ServerSpec:
    """Build a spec for a hosted MCP URL. Adds the Composio key only for Composio hosts."""
    url = url.strip()
    host = (urlparse(url).hostname or "").lower()
    headers = {}
    if composio_api_key and (host == "composio.dev" or host.endswith(".composio.dev")):
        key = composio_api_key.strip()
        if host == "connect.composio.dev":
            headers["x-consumer-api-key"] = key  # Composio Connect (consumer key)
        else:
            headers["x-api-key"] = key  # older per-server Composio MCP URLs (project key)
    return ServerSpec(name=name, url=url, headers=headers)


def merge_same_url(specs: list[ServerSpec]) -> list[ServerSpec]:
    """Connect once when two boxes hold the same URL (e.g. one Composio Connect URL).

    Composio Connect serves every connected app (YouTube, Drive, ...) from one
    endpoint, so opening it twice would only duplicate the same tools.
    """
    merged: list[ServerSpec] = []
    seen: dict[tuple, ServerSpec] = {}
    for spec in specs:
        if spec.local or not spec.url:
            merged.append(spec)
            continue
        key = (spec.url.rstrip("/"), tuple(sorted(spec.headers.items())))
        if key in seen:
            first = seen[key]
            if "composio" in (urlparse(spec.url).hostname or ""):
                first.name = "composio"
            continue
        copy = replace(spec, headers=dict(spec.headers))
        seen[key] = copy
        merged.append(copy)
    return merged


# Composio Connect sandbox tools that run arbitrary code; not needed here.
SKIPPED_TOOLS = {"COMPOSIO_REMOTE_WORKBENCH", "COMPOSIO_REMOTE_BASH_TOOL"}


def _http_error_text(status: int, body: str) -> str:
    hint = ""
    if status in (401, 403):
        hint = " (the server refused the request: check the API key and that it is the right kind of key)"
    elif status == 404:
        hint = " (wrong URL)"
    text = f"HTTP {status}{hint}"
    return f"{text}: {body.strip()}" if body.strip() else text


def describe_error(exc: BaseException) -> str:
    """Readable error text. Unwraps ExceptionGroups (anyio TaskGroups) to the real cause."""
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if status is not None:
        body = ""
        try:
            body = response.text[:300]
        except Exception:
            pass
        return _http_error_text(status, body)
    cause = exc.__cause__ or exc.__context__
    text = f"{type(exc).__name__}: {exc}"
    if cause is not None and not str(exc):
        text += f" <- {type(cause).__name__}: {cause}"
    return text[:500]


class MCPToolbox:
    """Holds open connections to several MCP servers and routes tool calls."""

    def __init__(self, specs: list[ServerSpec], on_event: EventCallback | None = None):
        self.specs = specs
        self.on_event = on_event or (lambda e: None)
        self.clients: dict[str, Client] = {}
        self.tools: dict[str, ToolRef] = {}   # gemini-safe name -> ToolRef
        self.errors: dict[str, str] = {}
        self._http_errors: dict[str, str] = {}  # last HTTP error per server (status + body)
        self._stack = AsyncExitStack()

    async def __aenter__(self) -> "MCPToolbox":
        for spec in self.specs:
            try:
                client = await self._stack.enter_async_context(self._make_client(spec))
                self.clients[spec.name] = client
                listed = await client.list_tools()
                for tool in listed.tools:
                    if tool.name in SKIPPED_TOOLS:
                        continue
                    key = _gemini_safe_name(f"{spec.name}__{tool.name}")
                    self.tools[key] = ToolRef(
                        server=spec.name,
                        tool_name=tool.name,
                        description=(tool.description or "")[:1024],
                        input_schema=tool.input_schema or {"type": "object", "properties": {}},
                    )
                self.on_event({"type": "connected", "server": spec.name, "tools": len(listed.tools)})
            except Exception as exc:  # keep going with the servers that work
                message = describe_error(exc)
                if spec.name in self._http_errors:
                    message = f"{self._http_errors[spec.name]} ({message})"
                self.errors[spec.name] = message
                self.on_event({"type": "connect_error", "server": spec.name, "error": self.errors[spec.name]})
        return self

    async def __aexit__(self, *exc_info) -> None:
        try:
            await self._stack.aclose()
        except Exception:
            pass  # a server closing badly must not hide the result

    def _make_client(self, spec: ServerSpec) -> Client:
        if spec.local:
            extra_env = {k: os.environ[k] for k in ("LEARNING_PATH_OUTPUT_DIR",) if k in os.environ}
            params = StdioServerParameters(command=sys.executable, args=[str(LOCAL_SERVER_SCRIPT)], env=extra_env)
            return Client(params, read_timeout_seconds=60)
        async def remember_http_error(response) -> None:
            # The MCP SDK turns HTTP errors into a generic message, so keep the real one.
            if response.status_code >= 400:
                body = ""
                try:
                    body = (await response.aread()).decode("utf-8", "replace")[:300]
                except Exception:
                    pass
                self._http_errors[spec.name] = _http_error_text(response.status_code, body)

        http_client = httpx2.AsyncClient(
            headers=spec.headers,
            timeout=httpx2.Timeout(60.0, read=120.0),
            event_hooks={"response": [remember_http_error]},
        )
        transport = streamable_http_client(spec.url, http_client=http_client)
        return Client(transport, read_timeout_seconds=120)

    async def call(self, safe_name: str, args: dict) -> dict:
        ref = self.tools.get(safe_name)
        if ref is None:
            return {"error": f"Unknown tool {safe_name}"}
        try:
            result = await self.clients[ref.server].call_tool(ref.tool_name, args or {})
        except Exception as exc:
            return {"error": describe_error(exc)}
        return _result_to_dict(result)


def _result_to_dict(result: Any) -> dict:
    """Turn an MCP CallToolResult into plain JSON for the model."""
    out: dict[str, Any] = {}
    if getattr(result, "is_error", False):
        out["is_error"] = True
    structured = getattr(result, "structured_content", None)
    if structured:
        out["structured"] = structured
    texts = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if text is not None:
            texts.append(text)
        else:
            texts.append(f"[{getattr(block, 'type', 'content')} block]")
    if texts:
        joined = "\n".join(texts)
        out["text"] = joined[:20000]  # keep the context window sane
    return out or {"text": ""}


# --------------------------------------------------------------------------- #
# LLM side (Gemini). Kept behind a tiny interface so tests can swap in a fake.
# --------------------------------------------------------------------------- #
@dataclass
class ToolCall:
    name: str
    args: dict
    id: str | None = None


@dataclass
class ModelTurn:
    text: str
    tool_calls: list[ToolCall]
    raw_content: Any = None  # provider message to append to the history


RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class GeminiModel:
    """Gemini behind the small start / next_turn / add_tool_results interface.

    Busy or rate-limited answers (429, 5xx) are retried with a growing wait,
    because Gemini often says "high demand, try again later" for a few seconds.
    """

    def __init__(self, api_key: str, model: str, retry_delays: tuple[float, ...] = (3, 8, 20)):
        from google import genai  # imported here so tests do not need a key

        self._genai = genai
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.retry_delays = retry_delays
        self.on_event: EventCallback = lambda e: None

    def _types(self):
        from google.genai import types

        return types

    def start(self, system_prompt: str, user_prompt: str, tools: dict[str, ToolRef]):
        types = self._types()
        decls = [
            types.FunctionDeclaration(
                name=name,
                description=ref.description or f"{ref.tool_name} from {ref.server}",
                parameters_json_schema=_clean_schema(ref.input_schema),
            )
            for name, ref in tools.items()
        ]
        self._config = types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=[types.Tool(function_declarations=decls)] if decls else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.4,
        )
        self._contents = [types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)])]

    async def _generate(self):
        from google.genai import errors

        attempt = 0
        while True:
            try:
                return await self.client.aio.models.generate_content(
                    model=self.model, contents=self._contents, config=self._config
                )
            except errors.APIError as exc:
                if exc.code not in RETRYABLE_STATUS or attempt >= len(self.retry_delays):
                    raise
                wait = self.retry_delays[attempt] + random.uniform(0, 1)
                attempt += 1
                self.on_event({
                    "type": "retry",
                    "attempt": attempt,
                    "of": len(self.retry_delays),
                    "status": exc.code,
                    "wait": round(wait, 1),
                })
                await asyncio.sleep(wait)

    async def next_turn(self) -> ModelTurn:
        resp = await self._generate()
        candidate = resp.candidates[0] if resp.candidates else None
        content = candidate.content if candidate else None
        if content is not None:
            self._contents.append(content)
        calls = [
            ToolCall(name=fc.name, args=dict(fc.args or {}), id=getattr(fc, "id", None))
            for fc in (resp.function_calls or [])
        ]
        text = ""
        if content is not None and content.parts:
            text = "".join(p.text for p in content.parts if getattr(p, "text", None) and not getattr(p, "thought", False))
        return ModelTurn(text=text, tool_calls=calls, raw_content=content)

    def add_tool_results(self, results: list[tuple[ToolCall, dict]]) -> None:
        types = self._types()
        parts = [
            types.Part(
                function_response=types.FunctionResponse(id=call.id, name=call.name, response=result)
            )
            for call, result in results
        ]
        self._contents.append(types.Content(role="user", parts=parts))


def _clean_schema(schema: dict) -> dict:
    """Make sure the schema is an object schema; Gemini rejects some extras."""
    schema = dict(schema or {})
    schema.setdefault("type", "object")
    schema.setdefault("properties", {})
    schema.pop("$schema", None)
    return schema


# --------------------------------------------------------------------------- #
# Agent loop
# --------------------------------------------------------------------------- #
@dataclass
class AgentResult:
    learning_path: str
    tool_log: list[dict]
    connection_errors: dict[str, str]


async def run_agent(
    goal: str,
    specs: list[ServerSpec],
    model: Any,
    storage_label: str,
    max_rounds: int = 12,
    on_event: EventCallback | None = None,
) -> AgentResult:
    """Connect to the MCP servers, let the model call tools, return the final Markdown."""
    on_event = on_event or (lambda e: None)
    tool_log: list[dict] = []
    if hasattr(model, "on_event"):
        model.on_event = on_event  # lets the UI show "Gemini busy, retrying"

    specs = merge_same_url(specs)
    async with MCPToolbox(specs, on_event=on_event) as box:
        if not box.tools:
            raise RuntimeError(
                "No MCP tools are available. Check your MCP URLs. Errors: "
                + json.dumps(box.errors)
            )
        system_prompt = SYSTEM_PROMPT.format(storage=storage_label)
        if any(ref.tool_name.startswith("COMPOSIO_") for ref in box.tools.values()):
            system_prompt += COMPOSIO_HINT
        model.start(system_prompt, build_user_prompt(goal, storage_label), box.tools)

        final_text = ""
        for round_no in range(1, max_rounds + 1):
            turn: ModelTurn = await model.next_turn()
            if turn.text:
                final_text = turn.text
            if not turn.tool_calls:
                break
            results = []
            for call in turn.tool_calls:
                on_event({"type": "tool_call", "round": round_no, "tool": call.name, "args": call.args})
                result = await box.call(call.name, call.args)
                entry = {"round": round_no, "tool": call.name, "args": call.args, "result": result}
                tool_log.append(entry)
                on_event({"type": "tool_result", **entry})
                results.append((call, result))
            model.add_tool_results(results)
        else:
            final_text = final_text or "Stopped after the maximum number of tool rounds."

    return AgentResult(learning_path=final_text.strip(), tool_log=tool_log, connection_errors=dict(box.errors))
