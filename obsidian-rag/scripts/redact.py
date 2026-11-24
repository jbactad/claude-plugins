"""Remove secrets and personal data from text before it reaches an LLM or the vault.

Two layers, both applied:

1. The vault's own gitleaks rules (`<vault>/.gitleaks.toml`), when the `gitleaks`
   binary is on PATH. A team vault keeps its leak rules there for its pre-commit
   hook, so captures are filtered by the same rules that guard commits.
2. Built-in patterns that need no tool: private keys, JWTs, well-known token
   prefixes, `key=value` secrets, URLs with a password, emails and phone numbers.

Redaction is best effort; the vault's pre-commit scan stays the last gate.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess

from config import VAULT_DIR

PLACEHOLDER = "[REDACTED]"
GITLEAKS_TIMEOUT_SECONDS = 20

_SECRET_KEYS = r"(?:password|passwd|pwd|passphrase|secret|app_secret|client_secret|api[_-]?key|access[_-]?key|private[_-]?key|token|auth[_-]?token|pin|otp)"

# (pattern, replacement). Order matters: whole-value patterns before generic ones.
_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S), PLACEHOLDER),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), PLACEHOLDER),
    (re.compile(r"\b(?:ghp|gho|ghs|ghu|github_pat|glpat|xox[abprs]|sk|sk-ant|rk|pk_live|sk_live|AKIA)[-_A-Za-z0-9]{16,}"), PLACEHOLDER),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._~+/=-]{16,}"), r"\1 " + PLACEHOLDER),
    # scheme://user:password@host -> keep user and host
    (re.compile(r"\b([a-z][a-z0-9+.-]*://[^\s:/@]+):[^\s@/]+@"), r"\1:" + PLACEHOLDER + "@"),
    # key = value / key: value / "key": "value"
    (re.compile(r"(?i)(\b" + _SECRET_KEYS + r"\b[\"']?\s*[:=]\s*[\"']?)([^\s\"',;]{4,})"), r"\1" + PLACEHOLDER),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    (re.compile(r"(?<![\w/])\+\d[\d ()-]{7,16}\d\b"), "[PHONE]"),
]


def _gitleaks_secrets(text: str) -> list[str]:
    """Secrets the vault's gitleaks rules find in `text`; empty when unavailable."""
    config = VAULT_DIR / ".gitleaks.toml"
    binary = shutil.which("gitleaks")
    if not binary or not config.exists():
        return []
    try:
        result = subprocess.run(
            [binary, "stdin", "--config", str(config), "--report-format", "json",
             "--report-path", "-", "--no-banner", "--exit-code", "0", "--log-level", "error"],
            input=text, capture_output=True, text=True, timeout=GITLEAKS_TIMEOUT_SECONDS,
        )
        findings = json.loads(result.stdout or "[]")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as e:
        logging.warning("gitleaks scan skipped: %s", e)
        return []
    return [f["Secret"] for f in findings if f.get("Secret")]


def redact(text: str) -> tuple[str, int]:
    """Return `text` with secrets and personal data replaced, and how many were replaced."""
    count = 0
    # Longest first, so a secret that contains another is replaced whole.
    for secret in sorted(set(_gitleaks_secrets(text)), key=len, reverse=True):
        hits = text.count(secret)
        if hits:
            text = text.replace(secret, PLACEHOLDER)
            count += hits
    for pattern, replacement in _PATTERNS:
        text, n = pattern.subn(replacement, text)
        count += n
    return text, count
