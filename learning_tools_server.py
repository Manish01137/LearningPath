"""Learning Tools MCP server (built for this project).

A small MCP server that gives the agent study-planning tools and a local
"save" tool, so the app also works without Google Drive or Notion.

Run it on its own:
    python learning_tools_server.py                  # stdio (default, used by the app)
    python learning_tools_server.py --http --port 8765   # Streamable HTTP at /mcp

You can also add it to Cursor / Claude Desktop / VS Code as a normal MCP server.
"""

from __future__ import annotations

import argparse
import math
import os
import re
from datetime import date, timedelta
from pathlib import Path

from mcp.server.mcpserver import MCPServer

OUTPUT_DIR = Path(os.getenv("LEARNING_PATH_OUTPUT_DIR", Path(__file__).parent / "output"))

server = MCPServer(
    name="learning-tools",
    instructions=(
        "Study-planning helpers: split a goal into a day-by-day schedule, "
        "estimate hours per topic, and save a learning path as a Markdown file."
    ),
)


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return slug[:60] or "learning-path"


@server.tool()
def build_study_schedule(
    topics: list[str],
    days: int,
    hours_per_day: float = 2.0,
    start_date: str | None = None,
) -> dict:
    """Spread a list of topics evenly over a number of days.

    Args:
        topics: Topics in the order they should be learned.
        days: Number of days available (1-90).
        hours_per_day: Study hours per day (0.5-12).
        start_date: Optional first day in YYYY-MM-DD format. Defaults to today.
    """
    topics = [t.strip() for t in topics if t and t.strip()]
    if not topics:
        raise ValueError("Give at least one topic.")
    days = max(1, min(int(days), 90))
    hours_per_day = max(0.5, min(float(hours_per_day), 12.0))
    first = date.fromisoformat(start_date) if start_date else date.today()

    per_day = math.ceil(len(topics) / days)
    schedule = []
    for i in range(days):
        chunk = topics[i * per_day:(i + 1) * per_day]
        if not chunk:
            chunk = ["Revision and practice project"]
        schedule.append(
            {
                "day": i + 1,
                "date": (first + timedelta(days=i)).isoformat(),
                "topics": chunk,
                "hours": hours_per_day,
            }
        )
    return {
        "total_days": days,
        "total_hours": round(days * hours_per_day, 1),
        "schedule": schedule,
    }


@server.tool()
def estimate_topic_hours(topics: list[str], level: str = "beginner") -> dict:
    """Give a rough hour estimate for each topic.

    Args:
        topics: Topics to estimate.
        level: beginner, intermediate or advanced.
    """
    factor = {"beginner": 1.5, "intermediate": 1.0, "advanced": 0.75}.get(level.lower(), 1.0)
    estimates = []
    for topic in topics:
        words = len(topic.split())
        base = 2 + min(words, 6) * 0.5  # longer topic names are usually broader
        estimates.append({"topic": topic, "hours": round(base * factor, 1)})
    return {
        "level": level,
        "estimates": estimates,
        "total_hours": round(sum(e["hours"] for e in estimates), 1),
    }


@server.tool()
def save_learning_path(title: str, markdown: str) -> dict:
    """Save a learning path as a Markdown file on the server.

    Args:
        title: Title of the learning path (used for the file name).
        markdown: Full learning path in Markdown.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUTPUT_DIR / f"{_slug(title)}.md"
    path.write_text(markdown, encoding="utf-8")
    return {"saved": True, "file": str(path.resolve()), "characters": len(markdown)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Learning Tools MCP server")
    parser.add_argument("--http", action="store_true", help="serve Streamable HTTP instead of stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.http:
        server.run("streamable-http", host=args.host, port=args.port)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
