from __future__ import annotations

import csv
import io
import json
from typing import Any


EXPORT_COLUMNS = [
    "telegram_message_id",
    "date",
    "sender_id",
    "sender_name",
    "sender_username",
    "text",
    "reply_to_message_id",
    "views",
    "forwards",
    "has_media",
    "media_type",
    "link",
]


def export_messages(
    import_info: dict[str, Any],
    messages: list[dict[str, Any]],
    format_name: str,
) -> tuple[bytes, str, str]:
    safe_name = "".join(
        char if char.isalnum() or char in "-_" else "_"
        for char in import_info["chat_title"]
    ).strip("_") or "telegram"

    if format_name == "json":
        content = json.dumps(
            {"import": import_info, "messages": messages},
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        return content, "application/json; charset=utf-8", f"{safe_name}.json"

    if format_name == "csv":
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=EXPORT_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(messages)
        return (
            b"\xef\xbb\xbf" + output.getvalue().encode("utf-8"),
            "text/csv; charset=utf-8",
            f"{safe_name}.csv",
        )

    if format_name == "md":
        lines = [
            f"# Telegram export: {import_info['chat_title']}",
            "",
            f"- Chat ID: `{import_info['chat_id']}`",
            f"- Imported: {import_info['imported_count']}",
            f"- Created: {import_info['created_at']}",
            "",
        ]
        for message in messages:
            sender = message.get("sender_name") or "Unknown"
            username = (
                f" (@{message['sender_username']})"
                if message.get("sender_username")
                else ""
            )
            lines.extend(
                [
                    f"## {sender}{username} — {message['date']}",
                    "",
                    message.get("text") or "_Media without text_",
                    "",
                ]
            )
        return (
            "\n".join(lines).encode("utf-8"),
            "text/markdown; charset=utf-8",
            f"{safe_name}.md",
        )

    raise ValueError("Підтримуються формати json, csv та md")
