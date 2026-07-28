from __future__ import annotations

from pathlib import Path

from scripts.check_secrets import PATTERNS, is_forbidden_artifact, scan_text


def test_patterns_detect_representative_tokens() -> None:
    assert PATTERNS["OpenRouter API key"].search(
        "sk-or-v1-" + "abcdefghijklmnopqrstuvwxyz123456"
    )
    assert PATTERNS["GitHub token"].search(
        "ghp_" + "abcdefghijklmnopqrstuvwxyz1234567890"
    )
    assert PATTERNS["Private key"].search(
        "-----BEGIN " + "PRIVATE KEY-----"
    )


def test_placeholders_are_ignored() -> None:
    content = (
        "OPENROUTER_API_KEY=<token>\n"
        "Example: sk-or-v1-abcdefghijklmnopqrstuvwxyz123456\n"
    )

    assert scan_text(content) == []


def test_local_data_and_secret_files_are_forbidden() -> None:
    assert is_forbidden_artifact(Path("data/export.json"))
    assert is_forbidden_artifact(Path(".env.local"))
    assert is_forbidden_artifact(Path("telegram.session-journal"))
    assert is_forbidden_artifact(Path("messages.sqlite3-wal"))
    assert not is_forbidden_artifact(Path(".env.example"))
    assert not is_forbidden_artifact(Path("docs/example.md"))
