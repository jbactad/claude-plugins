"""Path constants and configuration for obsidian-rag scripts."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path


# ── Plugin directory ───────────────────────────────────────────────────────────
SCRIPTS_DIR = Path(__file__).resolve().parent
PLUGIN_DIR = SCRIPTS_DIR.parent


# ── Vault resolution ───────────────────────────────────────────────────────────

def resolve_vault() -> Path:
    """Resolve vault root from OBSIDIAN_VAULT_PATH env var or cwd."""
    env_path = os.environ.get("OBSIDIAN_VAULT_PATH")
    if env_path:
        return Path(env_path).resolve()

    # Check if cwd looks like a vault
    cwd = Path.cwd()
    if (cwd / "wiki" / "index.md").exists():
        return cwd

    raise RuntimeError(
        "Cannot resolve vault path. "
        "Set OBSIDIAN_VAULT_PATH env var or run from the vault directory."
    )


def _make_vault_dirs(vault: Path) -> dict:
    wiki = vault / "wiki"
    return dict(
        VAULT_DIR=vault,
        RAW_DIR=vault / "raw",
        DAILY_DIR=vault / "daily",
        WIKI_DIR=wiki,
        OUTPUT_DIR=vault / "output",
        CONNECTIONS_DIR=wiki / "connections",
        QA_DIR=wiki / "qa",
        INDEX_FILE=wiki / "index.md",
        LOG_FILE=wiki / "log.md",
    )


try:
    _vault = resolve_vault()
    _dirs = _make_vault_dirs(_vault)
    VAULT_DIR: Path = _dirs["VAULT_DIR"]
    RAW_DIR: Path = _dirs["RAW_DIR"]
    DAILY_DIR: Path = _dirs["DAILY_DIR"]
    WIKI_DIR: Path = _dirs["WIKI_DIR"]
    OUTPUT_DIR: Path = _dirs["OUTPUT_DIR"]
    CONNECTIONS_DIR: Path = _dirs["CONNECTIONS_DIR"]
    QA_DIR: Path = _dirs["QA_DIR"]
    INDEX_FILE: Path = _dirs["INDEX_FILE"]
    LOG_FILE: Path = _dirs["LOG_FILE"]
    VAULT_CONFIGURED = True
except RuntimeError:
    VAULT_CONFIGURED = False
    # Provide dummy paths so imports don't fail — callers must check VAULT_CONFIGURED
    VAULT_DIR = DAILY_DIR = RAW_DIR = WIKI_DIR = OUTPUT_DIR = Path("/dev/null")
    CONNECTIONS_DIR = QA_DIR = VAULT_DIR
    INDEX_FILE = LOG_FILE = VAULT_DIR

# ── References ─────────────────────────────────────────────────────────────────
CONVENTIONS_FILE = PLUGIN_DIR / "skills" / "compile" / "references" / "vault-conventions.md"

# ── Compile state (in the vault, where the compile and audit skills read it) ───
# Each plugin version installs to a fresh directory, so state kept under
# SCRIPTS_DIR forgot every compiled file on update and drifted from the vault.
STATE_FILE = OUTPUT_DIR / "state.json"

# Capture state that must survive plugin updates. Each version installs to a fresh
# directory, so session cursors kept under SCRIPTS_DIR would reset on every update
# and make every open session re-summarize its history.
DATA_DIR = Path(os.environ.get("OBSIDIAN_RAG_DATA_DIR", Path.home() / ".claude" / "obsidian-rag"))

# ── Scope and automation switches ──────────────────────────────────────────────
# Comma-separated folders whose sessions may be captured and get the index injected,
# e.g. "~/Workspace/acme/backend,~/Workspace/acme/web". The vault itself is always
# allowed. Unset means every session, the behaviour before this switch existed.
PROJECTS_ENV = "OBSIDIAN_RAG_PROJECTS"

# Compiling daily logs into the wiki edits shared files without review, so the
# end-of-day automatic compile runs only when this is set to 1, true or yes.
AUTO_COMPILE = os.environ.get("OBSIDIAN_RAG_AUTO_COMPILE", "").strip().lower() in ("1", "true", "yes")


def project_allowed(cwd: str | None) -> bool:
    """Whether a session running in `cwd` is in scope for capture and context injection."""
    listed = [p.strip() for p in os.environ.get(PROJECTS_ENV, "").split(",") if p.strip()]
    if not listed:
        return True
    path = Path(cwd or os.getcwd()).expanduser().resolve()
    roots = [Path(p).expanduser().resolve() for p in listed]
    if VAULT_CONFIGURED:
        roots.append(VAULT_DIR.resolve())
    return any(path == root or root in path.parents for root in roots)


def vault_rules() -> str:
    """The vault's own rules (CLAUDE.md and .claude/rules/*.md), which win over the defaults."""
    if not VAULT_CONFIGURED:
        return ""
    files = [VAULT_DIR / "CLAUDE.md", *sorted((VAULT_DIR / ".claude" / "rules").glob("*.md"))]
    parts = [f"### {f.relative_to(VAULT_DIR)}\n\n{f.read_text(encoding='utf-8')}" for f in files if f.is_file()]
    return "\n\n".join(parts)


# ── Time helpers ───────────────────────────────────────────────────────────────

def now_iso() -> str:
    """Current datetime in ISO 8601 format."""
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def today_iso() -> str:
    """Current date in YYYY-MM-DD format."""
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
