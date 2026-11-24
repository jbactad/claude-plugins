# obsidian-rag

General-purpose Obsidian vault manager for Claude Code. Turns Claude into a librarian that compiles your source material into structured wiki articles, keeps the knowledge base consistent, answers questions from it with citations, and automatically captures what you learn in conversations.

## Features

- **5 skills**: compile, audit, query, capture, setup
- **4 lifecycle hooks**: incremental session capture and wiki context injection
- **Index-guided retrieval**: reads article catalog to answer questions without loading the full wiki
- **qmd integration**: optional hybrid search (BM25 + semantic + reranking) for vaults with 500+ articles
- **Project-scoped articles**: multi-project vaults supported via `project:` frontmatter
- **Incremental compilation**: SHA-256 hash tracking — only reprocesses changed files

## Vault Structure

```
vault/
├── raw/          — inbox: drop source files here
├── daily/        — auto-captured conversation logs (YYYY-MM-DD.md)
├── wiki/         — LLM-maintained knowledge base
│   ├── index.md           — topic navigator + article catalog (injected at session start)
│   ├── log.md             — append-only build log
│   ├── connections/       — cross-cutting articles spanning multiple topics
│   ├── qa/                — filed query answers
│   └── <topic>/           — one subfolder per topic
│       ├── index.md       — articles in this topic
│       └── <article>.md
└── output/       — audit reports and query exports
```

## Skills

| Skill | Triggers |
|-------|----------|
| `compile` | "compile my vault", "process raw files", "ingest sources", new files in `raw/` |
| `audit` | "audit my vault", "check wiki health", "find broken links", "lint my wiki" |
| `query` | "query my vault", "what does my wiki say about", "find information about" |
| `capture` | "capture a note", "save this to my vault", "jot this down" |
| `setup` | "set up my vault", "initialize obsidian-rag", "upgrade my vault", "update the setup" |

### compile

Processes source files from `raw/` (or `daily/`) into structured, interlinked wiki articles. Each article gets rich frontmatter (`title`, `aliases`, `tags`, `sources`, `created`, `updated`), a **Key Takeaways** section, a **Details** section, wiki links to related concepts, and a **Sources** section linking back to originating files.

Detects unprocessed files via SHA-256 hash tracking in `output/state.json`. Marks raw files with `processed: true` as a human-readable secondary marker.

```bash
uv run python scripts/compile.py                        # compile new raw/ files
uv run python scripts/compile.py --source daily         # compile daily logs
uv run python scripts/compile.py --source all           # both
uv run python scripts/compile.py --all                  # force recompile everything
uv run python scripts/compile.py --file raw/source.md   # compile a specific file
uv run python scripts/compile.py --dry-run
```

### audit

Seven health checks against the wiki. Writes a report to `output/audit-YYYY-MM-DD.md`.

| Check | Severity |
|-------|----------|
| Broken `[[wikilinks]]` | error |
| Orphan pages (zero inbound links) | warning |
| Orphan sources (uncompiled files) | warning |
| Stale articles (source changed since last compile) | warning |
| Missing backlinks (A→B but B↛A) | suggestion (auto-fixable) |
| Sparse articles (under 200 words) | suggestion |
| Contradictions across articles (LLM check) | warning |

```bash
uv run python scripts/lint.py                    # all checks
uv run python scripts/lint.py --structural-only  # skip LLM contradiction check (free)
uv run python scripts/lint.py --project backend  # scope contradictions to one project
```

### query

Answers questions by retrieving relevant articles and synthesizing them with `[[wiki link]]` citations.

**With qmd installed** (recommended for large vaults): uses hybrid BM25 + semantic search via the `mcp__qmd__query` tool for precise retrieval that scales to any vault size.

**Without qmd**: reads `wiki/index.md` to identify relevant articles without loading the full wiki, then greps for additional matches.

Supports `--file-back` to file the answer permanently as a Q&A article in `wiki/qa/`.

### capture

Quick-save notes, links, quotes, and ideas to `raw/` for later compilation. Writes timestamped files (`YYYY-MM-DD-topic-slug.md`) with frontmatter for `project`, `source`, `tags`, and `context`.

### setup

Initializes or upgrades a vault. Creates missing directories and files, checks `CLAUDE.md` completeness against the current plugin version, and optionally configures a qmd collection.

## Hooks

Hooks are installed at **user scope** and fire across all Claude Code sessions. They exit silently when no vault is configured, and when `OBSIDIAN_RAG_PROJECTS` is set they also skip sessions outside the listed folders (see Configuration).

| Hook | Behavior |
|------|----------|
| `SessionStart` | Injects the topic list from `wiki/index.md` (not the article catalog) and the most recent daily log as context |
| `SessionEnd` | Hands every turn not yet captured to a background flush process that extracts learnings into `daily/YYYY-MM-DD.md` |
| `PreCompact` | Same capture before auto-compaction (5+ new turns), so long sessions are logged while the work is fresh |
| `Stop` | Runs after every turn; captures an open session once 40 new turns pile up, 10+ turns are 2 hours old, or the turns cross midnight |

Capture is incremental: each session keeps a cursor in `~/.claude/obsidian-rag/cursors/` (override with `OBSIDIAN_RAG_DATA_DIR`; kept outside the plugin so updates don't reset it), so every turn is summarized exactly once however long the session runs, and parallel sessions never re-log each other's work. New turns are grouped by the local date they happened on and split into chunks of up to 15,000 characters; each chunk becomes one entry in that date's log, headed with its time span, repo and branch.

Session text is redacted before it is written to `pending/` or sent to the model, and each entry is redacted again before it reaches the daily log (`scripts/redact.py`): the vault's own `.gitleaks.toml` rules when the `gitleaks` binary is installed, plus built-in patterns for private keys, JWTs, common token prefixes, `key=value` secrets, URLs with a password, emails and phone numbers. Compile redacts its source files the same way. The vault's pre-commit scan stays the last gate.

The flush process uses the Claude Agent SDK to decide what's worth saving, then appends a structured entry to the daily log under a file lock. If a flush call fails, its context is kept as `~/.claude/obsidian-rag/pending/failed-*.md` (there is no automatic replay yet). With `OBSIDIAN_RAG_AUTO_COMPILE=1`, after 6 PM local time it also triggers `compile.py --source daily` as a detached background process if today's log has changed since last compilation. That compile edits wiki articles and indexes without review, so it is off by default.

## Installation

```
/plugin marketplace add jbactad/claude-plugins
/plugin install obsidian-rag@jbactad-plugins
```

## Quick Start

```bash
# 1. Set vault path in your shell profile
export OBSIDIAN_VAULT_PATH=~/path/to/your/vault

# 2. Initialize the vault
# "set up my vault at ~/path/to/your/vault"

# 3. Drop source files and compile
# → copy files to raw/
# "compile my vault"

# 4. Query the knowledge base
# "what does my wiki say about X?"
```

## Configuration

Set `OBSIDIAN_VAULT_PATH` in your shell profile (`~/.zshrc` or `~/.bashrc`) to point to your vault root. Without this, the hooks fall back to checking whether the current working directory contains a `wiki/` folder.

```bash
export OBSIDIAN_VAULT_PATH=~/Documents/my-vault
```

Optional switches:

| Variable | Effect |
|---|---|
| `OBSIDIAN_RAG_PROJECTS` | Comma-separated folders whose sessions are captured and get the index injected, e.g. `~/work/backend,~/work/web`. The vault is always included. Unset: every session |
| `OBSIDIAN_RAG_AUTO_COMPILE` | `1` turns on the unattended end-of-day compile of `daily/` into the wiki. Unset: compile only when you ask |
| `OBSIDIAN_RAG_DATA_DIR` | Where capture cursors and pending chunks live. Default `~/.claude/obsidian-rag` |

Compile also reads the vault's own rules, `CLAUDE.md` and `.claude/rules/*.md`, and follows them over the plugin's default conventions where they differ (for example extra frontmatter fields). Query starts from the topic list and reads only the articles it needs.

## Optional: qmd Hybrid Search

For vaults with 500+ articles, install the [qmd plugin](https://github.com/tobi/qmd) to enable hybrid BM25 + semantic + LLM reranking search. The query skill automatically detects and uses it when available.

```bash
/plugin marketplace add tobi/qmd
/plugin install qmd@qmd

# Register your wiki as a collection
qmd collection add $OBSIDIAN_VAULT_PATH/wiki --name vault
qmd context add qmd://vault "Knowledge base wiki articles"
qmd embed

# Keep current after each compile
qmd update && qmd embed
```

## Requirements

- [uv](https://docs.astral.sh/uv/) — Python package manager used by all scripts and hooks
- Python 3.12+
- Claude Code CLI
- (Optional) [qmd](https://github.com/tobi/qmd) for hybrid search at scale

## License

MIT
