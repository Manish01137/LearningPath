"""Configuration for the Learning Path Generator.

Values come from environment variables (or a local .env file) so that no
secret is ever written into the code. Everything here can also be typed
into the Streamlit sidebar at runtime.
"""

import os

from dotenv import load_dotenv

load_dotenv()

# Google AI Studio key for Gemini
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

# Remote MCP server URLs (Composio, Pipedream or Smithery all work)
YOUTUBE_MCP_URL = os.getenv("YOUTUBE_MCP_URL", "")
GOOGLE_DRIVE_MCP_URL = os.getenv("GOOGLE_DRIVE_MCP_URL", "")
NOTION_MCP_URL = os.getenv("NOTION_MCP_URL", "")

# Optional: some Composio MCP URLs also need your Composio API key as a header
COMPOSIO_API_KEY = os.getenv("COMPOSIO_API_KEY", "")

# Safety limit on how many tool-calling rounds the agent may take
MAX_TOOL_ROUNDS = int(os.getenv("MAX_TOOL_ROUNDS", "15"))
