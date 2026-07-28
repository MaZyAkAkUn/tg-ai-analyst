import json

from app.exporting import export_messages


IMPORT_INFO = {
    "id": "x",
    "chat_id": 123,
    "chat_title": "Тестовий чат",
    "imported_count": 1,
    "created_at": "2026-01-01T00:00:00+00:00",
}
MESSAGES = [
    {
        "telegram_message_id": 1,
        "date": "2026-01-01T00:00:00+00:00",
        "sender_id": 2,
        "sender_name": "Ірина",
        "sender_username": "iryna",
        "text": "Привіт",
        "reply_to_message_id": None,
        "views": 5,
        "forwards": 0,
        "has_media": False,
        "media_type": None,
        "link": None,
    }
]


def test_json_export_is_utf8_and_structured() -> None:
    content, media_type, filename = export_messages(IMPORT_INFO, MESSAGES, "json")
    payload = json.loads(content.decode("utf-8"))
    assert payload["messages"][0]["text"] == "Привіт"
    assert media_type.startswith("application/json")
    assert filename.endswith(".json")


def test_csv_export_has_excel_utf8_bom() -> None:
    content, _, filename = export_messages(IMPORT_INFO, MESSAGES, "csv")
    assert content.startswith(b"\xef\xbb\xbf")
    assert "Привіт" in content.decode("utf-8-sig")
    assert filename.endswith(".csv")
