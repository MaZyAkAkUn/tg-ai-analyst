from io import BytesIO

import qrcode

from app.telegram_service import TelegramService


def test_normalize_public_and_private_telegram_links() -> None:
    assert TelegramService._normalize_entity("https://t.me/example/123") == "example"
    assert TelegramService._normalize_entity("@example") == "example"
    assert TelegramService._normalize_entity("-100123") == -100123
    assert TelegramService._normalize_entity("https://t.me/c/987654/42") == -100987654


def test_qr_png_backend_is_installed() -> None:
    buffer = BytesIO()
    qrcode.make("tg://login?token=test").save(buffer, format="PNG")
    assert buffer.getvalue().startswith(b"\x89PNG")
