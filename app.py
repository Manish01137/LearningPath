"""Streamlit UI for the MCP Learning Path Generator.

Run:  streamlit run app.py
"""

from __future__ import annotations

import asyncio
import json

import streamlit as st

import config
from utils import GeminiModel, ServerSpec, remote_spec, run_agent

st.set_page_config(page_title="MCP Learning Path Generator", page_icon="🎓", layout="wide")

# ----------------------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Configuration")
    api_key = st.text_input("Google AI Studio (Gemini) API key", value=config.GEMINI_API_KEY, type="password")
    model_name = st.text_input("Gemini model", value=config.GEMINI_MODEL)

    st.subheader("MCP servers")
    youtube_url = st.text_input("YouTube MCP URL", value=config.YOUTUBE_MCP_URL, type="password",
                                help="From Composio (New Server > YouTube), Pipedream or Smithery.")
    storage = st.radio("Save the learning path to", ["Google Drive", "Notion", "Local file (built-in server)"])
    drive_url = notion_url = ""
    if storage == "Google Drive":
        drive_url = st.text_input("Google Drive MCP URL", value=config.GOOGLE_DRIVE_MCP_URL, type="password")
    elif storage == "Notion":
        notion_url = st.text_input("Notion MCP URL", value=config.NOTION_MCP_URL, type="password")
    composio_key = st.text_input("Composio API key (only if your URL needs it)",
                                 value=config.COMPOSIO_API_KEY, type="password")
    use_local = st.checkbox("Use built-in Learning Tools MCP server", value=True,
                            help="Study schedule + hour estimates + local save. Runs on this machine.")
    st.caption("Keys stay in this browser session. Nothing is stored in the code.")

# ----------------------------------------------------------------------------- main
st.title("🎓 Learning Path Generator")
st.write("Powered by **Gemini** and the **Model Context Protocol (MCP)**: "
         "YouTube for videos, Google Drive or Notion for saving, plus a custom study-planner MCP server.")

goal = st.text_area("Your learning goal", placeholder="I want to learn Python basics in 5 days",
                    height=90)
generate = st.button("Generate Learning Path", type="primary")


def _build_specs() -> tuple[list[ServerSpec], str]:
    specs: list[ServerSpec] = []
    if youtube_url.strip():
        specs.append(remote_spec("youtube", youtube_url, composio_key))
    if storage == "Google Drive" and drive_url.strip():
        specs.append(remote_spec("drive", drive_url, composio_key))
        label = "the Google Drive tools"
    elif storage == "Notion" and notion_url.strip():
        specs.append(remote_spec("notion", notion_url, composio_key))
        label = "the Notion tools"
    else:
        label = "the learning-tools save_learning_path tool"
    if use_local or storage.startswith("Local"):
        specs.append(ServerSpec(name="learning", local=True))
    return specs, label


if generate:
    problems = []
    if not api_key.strip():
        problems.append("Add your Gemini API key in the sidebar.")
    if not goal.strip():
        problems.append("Type a learning goal.")
    if not youtube_url.strip():
        problems.append("Add your YouTube MCP URL in the sidebar.")
    if storage == "Google Drive" and not drive_url.strip():
        problems.append("Add your Google Drive MCP URL, or pick another place to save.")
    if storage == "Notion" and not notion_url.strip():
        problems.append("Add your Notion MCP URL, or pick another place to save.")
    for p in problems:
        st.warning(p)

    if not problems:
        specs, storage_label = _build_specs()
        status = st.status("Working on your learning path...", expanded=True)
        log_lines: list[str] = []

        def on_event(event: dict) -> None:
            kind = event["type"]
            if kind == "connected":
                status.write(f"✅ Connected to **{event['server']}** MCP server ({event['tools']} tools)")
            elif kind == "connect_error":
                status.write(f"⚠️ Could not connect to **{event['server']}**: {event['error']}")
            elif kind == "retry":
                status.write(f"⏳ Gemini is busy (HTTP {event['status']}). Retry {event['attempt']} of {event['of']} "
                             f"in {event['wait']} s...")
            elif kind == "nudge":
                status.write("↪️ Gemini stopped early; asking it to finish: " + "; ".join(event["missing"]))
            elif kind == "tool_call":
                status.write(f"🔧 Round {event['round']}: calling `{event['tool']}`")
            elif kind == "tool_result":
                ok = "❌" if event["result"].get("is_error") or event["result"].get("error") else "✔️"
                status.write(f"{ok} `{event['tool']}` returned")

        try:
            model = GeminiModel(api_key=api_key.strip(), model=model_name.strip() or config.GEMINI_MODEL)
            result = asyncio.run(
                run_agent(goal, specs, model, storage_label,
                          max_rounds=config.MAX_TOOL_ROUNDS, on_event=on_event)
            )
        except Exception as exc:
            status.update(label="Something went wrong", state="error")
            st.error(f"{type(exc).__name__}: {exc}")
            if getattr(exc, "code", None) in (429, 503):
                st.info("Gemini was still busy after several retries. Wait a minute and click Generate again, "
                        "or try another model name in the sidebar.")
        else:
            status.update(label=f"Done: {len(result.tool_log)} MCP tool calls", state="complete", expanded=False)
            st.subheader("Your learning path")
            st.markdown(result.learning_path or "_The model returned no text._")
            st.download_button("Download as Markdown", result.learning_path,
                               file_name="learning-path.md", mime="text/markdown")
            with st.expander(f"MCP tool calls ({len(result.tool_log)})"):
                for entry in result.tool_log:
                    st.markdown(f"**Round {entry['round']} · `{entry['tool']}`**")
                    st.code(json.dumps(entry["args"], indent=2)[:3000], language="json")
                    st.code(json.dumps(entry["result"], indent=2)[:3000], language="json")
            if result.connection_errors:
                st.info("Some servers could not connect: " + json.dumps(result.connection_errors))
