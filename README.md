# MCP Learning Path Generator

A Streamlit app that turns a learning goal ("I want to learn Python basics in 5 days") into a day-by-day learning path. A Gemini agent uses **Model Context Protocol (MCP)** tools to find real YouTube videos and save the plan to Google Drive or Notion.

Built for the NxtWave MCP Mega Workshop, Project 5 (Learning Path Generator), written from scratch with a few additions:

- **Multi-server MCP client.** Connects to several remote MCP servers at once (Composio, Pipedream or Smithery URLs) over Streamable HTTP and routes each tool call to the right server.
- **Custom MCP server** (`learning_tools_server.py`). My own MCP server with study-planning tools. It runs over stdio or HTTP, and works in Cursor, VS Code or Claude Desktop too.
- **Visible agent loop.** The UI shows every MCP tool call and its result, which is what the submission screenshots need.
- **No secrets in code.** Keys come from the sidebar or a local `.env`.

## How it works

```
Streamlit UI  ->  Gemini (function calling)  ->  MCP tools
                                                 ├─ YouTube MCP       (find videos)
                                                 ├─ Google Drive MCP  or  Notion MCP  (save the plan)
                                                 └─ learning-tools MCP (schedule, hour estimates, local save)
              <-  personalized learning path (Markdown)
```

1. The app opens a connection to each MCP server and lists its tools.
2. The tools are given to Gemini as function declarations.
3. Gemini calls tools, the app runs them on the right MCP server and sends the results back. This repeats until Gemini writes the final plan (max 12 rounds).

## Project structure

| File | What it does |
|---|---|
| `app.py` | Streamlit UI: sidebar config, goal input, live tool-call log, result and download |
| `utils.py` | MCP toolbox (connects to servers, routes calls) and the Gemini agent loop |
| `prompt.py` | System prompt and user prompt template |
| `config.py` | Reads keys and URLs from environment variables / `.env` |
| `learning_tools_server.py` | Custom MCP server: `build_study_schedule`, `estimate_topic_hours`, `save_learning_path` |
| `tests/test_agent.py` | Offline tests (real MCP connections, fake LLM) |
| `examples/cursor-mcp.json` | Example config to add the servers to Cursor |

## Setup

Needs Python 3.11 or newer.

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # optional: fill in keys here instead of the sidebar
```

### Keys and URLs you need

1. **Gemini API key:** Google AI Studio > Get API key > Create API key.
2. **YouTube MCP URL** (required): Composio > New Server > YouTube > connect your Google account > copy the URL. It looks like `https://backend.composio.dev/v3/mcp/<id>/mcp?user_id=<id>`.
3. **Google Drive or Notion MCP URL** (pick one): same steps, choosing Google Drive or Notion.
4. **Composio API key** (needed for connect.composio.dev URLs): Composio > Settings > Sessions & API Key > Copy. Put it in COMPOSIO_API_KEY in .env or the sidebar. The app sends it only to composio.dev addresses: as x-consumer-api-key for `https://connect.composio.dev/mcp`, and as x-api-key for older per-server URLs.

   **Composio Connect (one URL for every app):** `https://connect.composio.dev/mcp` serves all the apps connected in your Composio account (YouTube, Google Drive, Notion). You can put the same URL in the YouTube and Drive boxes; the app connects once and labels it `composio`. Composio exposes meta-tools (COMPOSIO_SEARCH_TOOLS, COMPOSIO_MULTI_EXECUTE_TOOL and others), and the prompt tells Gemini how to use them. The two sandbox tools (remote workbench and bash) are left out. If a server can't connect, the app shows the real HTTP status and message.

Pipedream or Smithery URLs work the same way. Paste them in the same fields.

## Run

```bash
streamlit run app.py
```

Open http://localhost:8501, fill in the sidebar, type a goal and click **Generate Learning Path**.

### Use the custom MCP server on its own

```bash
python learning_tools_server.py                       # stdio (for Cursor / Claude Desktop)
python learning_tools_server.py --http --port 8765    # Streamable HTTP at http://127.0.0.1:8765/mcp
```

To add it to Cursor, copy `examples/cursor-mcp.json` into Cursor's MCP settings and set the full path.

## Tests

```bash
pytest -q
```

They start the custom MCP server over stdio and HTTP, check the tool listing and routing, run the agent loop with a fake model, check that a broken server URL doesn't stop the others, and check the Streamlit form validation. They need no API keys.

## Demo steps (for the submission screenshots)

1. Open the project in Cursor or VS Code so the file tree shows (screenshot 1: project files).
2. Run `streamlit run app.py`, fill in the sidebar, type `I want to learn Python basics in 5 days` (screenshot 2: user input).
3. Click **Generate Learning Path**. The status box lists each MCP connection and tool call. When it's done, open **MCP tool calls** (screenshot 3: result and tool calls).
4. Open your Google Drive or Notion to show the saved learning path.
5. Upload the screenshots to Cloudinary and paste the links in the submission form.

## Deploy (Streamlit Community Cloud)

1. Push this folder to a GitHub repo (`.env` is in `.gitignore`).
2. On share.streamlit.io choose the repo, branch and `app.py`.
3. Add secrets in the app's settings (same names as `.env.example`), or leave them empty and type them in the sidebar.

## Also here: Project 2 (Gmail) without any API key
`gmail-project/` has a no-code version of the cheat sheet's Gmail project that runs inside
Cursor with Composio's MCP server (LinkedIn profile, then a cover letter sent by Gmail).
See `gmail-project/README.md`.
