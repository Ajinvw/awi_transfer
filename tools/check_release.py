"""Repository hygiene and secrets check. Usage: python tools/check_release.py <folder>

Fails (exit 1) on likely secrets, personal paths, private or oversized files. It looks for common patterns only
and is not a guarantee. Also enable GitHub secret scanning and push protection.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SKIP_DIRS = {".git", ".venv", ".venv-tools", "__pycache__", ".pytest_cache", ".ruff_cache", "build", "dist", "Req"}
#: Ignored only when scanning a working folder; in a publishable folder their presence is a failure.
LOCAL_ONLY = {"packaging/awi.ico"}
FORBIDDEN_SUFFIXES = {
    ".exe", ".dll", ".pyd", ".pyc", ".zip", ".msi", ".whl", ".gz", ".7z", ".sqlite3", ".db", ".log", ".awipart",
    ".pfx", ".p12", ".pem", ".key", ".cer", ".tmp", ".docx", ".pdf", ".heic", ".mov", ".mp4",
}  # fmt: skip
FORBIDDEN_NAMES = {".env", "id_rsa", "credentials.json", "settings.local.json", "thumbs.db", "desktop.ini"}
MAX_BYTES = 2 * 1024 * 1024
ALLOWED_EMAILS = {"vwajin@gmail.com", "noreply@anthropic.com"}

PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    "API key": re.compile(r"\b(?:sk-[A-Za-z0-9_-]{24,}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,})\b"),
    "hard-coded secret": re.compile(
        r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token)\b\s*[:=]\s*['\"][^'\"\s${}<>]{8,}['\"]"
    ),
    "personal Windows path": re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+(?!someone\b|<|\.\.\.)[A-Za-z0-9._-]+"),
    "development folder": re.compile(r"(?i)Ajin[_ ]Work"),
}
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@(?:gmail|outlook|hotmail|yahoo|proton|icloud)\.[A-Za-z]{2,}\b")


def check(root: Path, *, working_folder: bool = True) -> list[str]:
    problems = []
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if not path.is_file() or any(p in SKIP_DIRS or p.endswith(".egg-info") for p in parts[:-1]):
            continue
        name = "/".join(parts)
        if working_folder and name in LOCAL_ONLY:
            continue
        if path.name.lower() in FORBIDDEN_NAMES or path.suffix.lower() in FORBIDDEN_SUFFIXES:
            problems.append(f"{name}: file type that must not be published")
            continue
        if path.stat().st_size > MAX_BYTES:
            problems.append(f"{name}: larger than {MAX_BYTES // 1024 // 1024} MB")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # images
        if name == "tools/check_release.py":
            continue  # this file describes the patterns
        for label, pattern in PATTERNS.items():
            if match := pattern.search(text):
                line = text.count("\n", 0, match.start()) + 1
                problems.append(f"{name}:{line}: {label}")
        for email in set(EMAIL.findall(text)) - ALLOWED_EMAILS:
            problems.append(f"{name}: unexpected personal email address ({email.split('@')[1]})")
    return problems


if __name__ == "__main__":
    found = check(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve())
    for problem in found:
        print(problem)
    print(f"release check: {len(found)} problem(s)")
    sys.exit(1 if found else 0)
