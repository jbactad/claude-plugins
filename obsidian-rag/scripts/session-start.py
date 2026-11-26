#!/usr/bin/env python3
"""
SessionStart hook — injects wiki knowledge index and recent daily log into
every Claude Code session opened in the vault directory.

Outputs JSON with additionalContext that Claude sees at session start.
No API calls — pure local I/O.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Recursion guard: exit immediately if this session was spawned by flush.py, which
# runs Claude Code, which fires SessionStart again. Without this the flush agent's
# own session receives the full knowledge index as context.
if os.environ.get("CLAUDE_INVOKED_BY"):
    sys.exit(0)

# Add scripts dir to path so config/utils are importable
sys.path.insert(0, str(Path(__file__).resolve().parent))

from config import DAILY_DIR, INDEX_FILE, VAULT_DIR, VAULT_CONFIGURED, project_allowed

if not VAULT_CONFIGURED:
    sys.exit(0)  # No vault configured — skip silently

try:
    _hook_input = json.load(sys.stdin)
except (json.JSONDecodeError, ValueError):
    _hook_input = {}
if not project_allowed(_hook_input.get("cwd")):
    sys.exit(0)  # Session outside OBSIDIAN_RAG_PROJECTS — inject nothing

# Persist vault path so SessionEnd/PreCompact hooks inherit it
env_file = os.environ.get("CLAUDE_ENV_FILE")
if env_file and not os.environ.get("OBSIDIAN_VAULT_PATH"):
    with open(env_file, "a") as f:
        f.write(f"OBSIDIAN_VAULT_PATH={VAULT_DIR}\n")

MAX_CONTEXT_CHARS = 20_000
MAX_LOG_LINES = 30
# The daily log usually describes another session's work; keep only its most
# recent entries in the session context and point at the file for the rest.
MAX_LOG_CHARS = 1_500


def get_recent_log() -> str:
    """Read the most recent daily log (today or yesterday)."""
    today = datetime.now(timezone.utc).astimezone()
    for offset in range(2):
        date = today - timedelta(days=offset)
        log_path = DAILY_DIR / f"{date.strftime('%Y-%m-%d')}.md"
        if log_path.exists():
            lines = log_path.read_text(encoding="utf-8").splitlines()
            recent = lines[-MAX_LOG_LINES:] if len(lines) > MAX_LOG_LINES else lines
            text = "\n".join(recent)
            if len(text) > MAX_LOG_CHARS:
                text = (
                    f"(earlier entries omitted; full log: {log_path})\n...\n"
                    + text[-MAX_LOG_CHARS:]
                )
            return text
    return "(no recent daily log)"


def build_context() -> str:
    today = datetime.now(timezone.utc).astimezone()
    parts = [f"## Today\n{today.strftime('%A, %B %d, %Y')}"]

    index_content = None
    if INDEX_FILE.exists():
        index_content = INDEX_FILE.read_text(encoding="utf-8")
        # Inject topics only. The article catalog grows with the vault and crowds
        # out the session context; the query skill reads it from index.md on demand.
        articles_at = index_content.find("\n## Articles")
        if articles_at != -1:
            index_content = (
                index_content[:articles_at]
                + f"\n\n(Article catalog omitted; see {INDEX_FILE.relative_to(VAULT_DIR)} or use the query skill.)\n"
            )

    if index_content:
        parts.append(f"## Knowledge Base Index\n\n{index_content}")
    else:
        parts.append("## Knowledge Base Index\n\n(empty — run /compile to build the knowledge base)")

    recent_log = get_recent_log()
    parts.append(f"## Recent Daily Log\n\n{recent_log}")

    context = "\n\n---\n\n".join(parts)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "\n\n...(truncated)"
    return context


def main() -> None:
    context = build_context()
    output = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": context,
        }
    }
    print(json.dumps(output))


if __name__ == "__main__":
    main()
