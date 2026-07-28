"""Fail when files eligible for Git contain common secret patterns.

This is a lightweight repository guard, not a replacement for GitHub secret
scanning or a dedicated scanner such as Gitleaks. It intentionally prints only
the secret category and location, never the matched value.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
MAX_FILE_SIZE = 5 * 1024 * 1024

FORBIDDEN_NAMES = {
    ".env",
    "id_rsa",
    "id_ed25519",
}
FORBIDDEN_SUFFIXES = {
    ".key",
    ".p12",
    ".pfx",
    ".pem",
    ".session",
    ".sqlite",
    ".sqlite3",
}
IGNORED_PARTS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".tmp",
    "data",
}
IGNORED_CONTENT_FILES = {
    "package-lock.json",
}

PATTERNS: dict[str, re.Pattern[str]] = {
    "OpenRouter API key": re.compile(r"sk-or-v1-[A-Za-z0-9_-]{16,}"),
    "OpenAI-style API key": re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    "GitLab token": re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}\b"),
    "AWS access key": re.compile(r"\bAKIA[A-Z0-9]{16}\b"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    "JWT": re.compile(
        r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\."
        r"[A-Za-z0-9_-]{10,}\b"
    ),
    "Private key": re.compile(r"-----BEGIN(?: [A-Z]+)? PRIVATE KEY-----"),
}

PLACEHOLDER_MARKERS = (
    "example",
    "placeholder",
    "your_",
    "your-",
    "<token>",
    "<secret>",
    "<api",
    "sk-or-v1-…",
    "sk-or-v1-...",
)


def git_candidates() -> list[Path]:
    """Return tracked and non-ignored untracked files, or a safe walk fallback."""
    try:
        result = subprocess.run(
            [
                "git",
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
            ],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        result = None

    if result and result.stdout:
        candidates = [
            ROOT / item.decode("utf-8", errors="surrogateescape")
            for item in result.stdout.split(b"\0")
            if item
        ]
        return sorted(path for path in candidates if path.is_file())

    return sorted(
        path
        for path in ROOT.rglob("*")
        if path.is_file() and not any(part in IGNORED_PARTS for part in path.parts)
    )


def scan_text(text: str) -> list[tuple[str, int]]:
    findings: list[tuple[str, int]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        normalized = line.lower()
        if any(marker in normalized for marker in PLACEHOLDER_MARKERS):
            continue
        for category, pattern in PATTERNS.items():
            if pattern.search(line):
                findings.append((category, line_number))
    return findings


def scan_file(path: Path) -> list[tuple[str, int]]:
    if path.name in IGNORED_CONTENT_FILES or path.stat().st_size > MAX_FILE_SIZE:
        return []
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    return scan_text(text)


def is_forbidden_artifact(relative: Path) -> bool:
    lower_name = relative.name.lower()
    if relative.parts and relative.parts[0].lower() == "data":
        return True
    if lower_name.startswith(".env") and lower_name != ".env.example":
        return True
    if lower_name in FORBIDDEN_NAMES:
        return True
    if relative.suffix.lower() in FORBIDDEN_SUFFIXES:
        return True
    return bool(
        re.search(
            r"(?:\.session|\.sqlite3?|\.db)(?:-journal|-shm|-wal)?$",
            lower_name,
        )
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()

    findings: list[str] = []
    candidates = git_candidates()
    for path in candidates:
        relative = path.relative_to(ROOT)
        if is_forbidden_artifact(relative):
            findings.append(f"forbidden sensitive file: {relative}")
            continue
        for category, line_number in scan_file(path):
            findings.append(f"{category}: {relative}:{line_number}")

    if findings:
        print("Potential secrets or sensitive artifacts detected:", file=sys.stderr)
        for finding in findings:
            print(f"  - {finding}", file=sys.stderr)
        print("Matched values are intentionally not printed.", file=sys.stderr)
        return 1

    print(f"Secret scan passed ({len(candidates)} Git-eligible files checked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
