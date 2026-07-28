from __future__ import annotations

import json
from html import escape
from typing import Any

from app.markdown_rendering import render_markdown


def safe_filename(value: str) -> str:
    cleaned = "".join(
        char if char.isalnum() or char in "-_" else "_"
        for char in value
    ).strip("_")
    return cleaned[:100] or "telegram-analysis"


def analysis_report_markdown(
    analysis: dict[str, Any],
    import_info: dict[str, Any],
) -> str:
    usage = analysis.get("usage") or {}
    lines = [
        f"# Аналіз: {import_info['chat_title']}",
        "",
        f"- **Модель:** `{analysis['model']}`",
        f"- **Створено:** {analysis['created_at']}",
        f"- **Повідомлень у запиті:** {analysis['included_count']}",
        f"- **Символів у запиті:** {analysis['request_chars']}",
    ]
    if usage.get("total_tokens") is not None:
        lines.append(f"- **Використано токенів:** {usage['total_tokens']}")
    if analysis.get("truncated"):
        lines.append("- **Корпус обрізано лімітом символів:** так")
    lines.extend(
        [
            "",
            "## Завдання",
            "",
            analysis["instruction"],
            "",
            "## Результат",
            "",
            analysis["result"],
            "",
        ]
    )
    return "\n".join(lines)


def analysis_report_html(
    analysis: dict[str, Any],
    import_info: dict[str, Any],
) -> str:
    markdown = analysis_report_markdown(analysis, import_info)
    body = render_markdown(markdown)
    title = escape(f"Аналіз: {import_info['chat_title']}")
    return f"""<!doctype html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    body {{ max-width: 960px; margin: 40px auto; padding: 0 24px;
      font: 16px/1.65 system-ui, sans-serif; color: #17202a; }}
    h1, h2, h3 {{ line-height: 1.25; }}
    table {{ border-collapse: collapse; display: block; overflow-x: auto; }}
    th, td {{ border: 1px solid #ccd3da; padding: 8px 10px; text-align: left; }}
    th {{ background: #f1f4f6; }}
    pre {{ background: #f4f6f8; padding: 14px; overflow-x: auto; }}
    code {{ background: #f4f6f8; padding: 2px 4px; }}
    blockquote {{ border-left: 4px solid #9aa6b2; margin-left: 0;
      padding-left: 16px; color: #52606d; }}
  </style>
</head>
<body>{body}</body>
</html>"""


def export_analysis(
    analysis: dict[str, Any],
    import_info: dict[str, Any],
    format_name: str,
) -> tuple[bytes, str, str]:
    base = safe_filename(
        f"{import_info['chat_title']}_{analysis['created_at'][:10]}"
    )
    if format_name == "md":
        return (
            analysis_report_markdown(analysis, import_info).encode("utf-8"),
            "text/markdown; charset=utf-8",
            f"{base}.md",
        )
    if format_name == "html":
        return (
            analysis_report_html(analysis, import_info).encode("utf-8"),
            "text/html; charset=utf-8",
            f"{base}.html",
        )
    if format_name == "json":
        payload = {
            "analysis": analysis,
            "import": import_info,
        }
        return (
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json; charset=utf-8",
            f"{base}.json",
        )
    raise ValueError("Підтримуються формати md, html та json")
