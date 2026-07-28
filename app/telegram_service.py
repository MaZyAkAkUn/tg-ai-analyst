from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import qrcode
from telethon import TelegramClient, errors
from telethon.tl.types import Channel, Chat, User

from app.models import ImportInput


class TelegramService:
    def __init__(
        self,
        session_path: Path,
        api_id: int | None = None,
        api_hash: str | None = None,
    ):
        self.session_path = session_path
        self.api_id = api_id
        self.api_hash = api_hash
        self.client: TelegramClient | None = None
        self._lock = asyncio.Lock()
        self._qr_task: asyncio.Task[None] | None = None
        self._auth_state: dict[str, Any] = {
            "status": "not_configured" if not self.configured else "disconnected",
            "error": None,
        }

    @property
    def configured(self) -> bool:
        return bool(self.api_id and self.api_hash)

    async def configure(self, api_id: int, api_hash: str) -> None:
        async with self._lock:
            changed = api_id != self.api_id or api_hash != self.api_hash
            self.api_id = api_id
            self.api_hash = api_hash
            if changed and self.client:
                await self.client.disconnect()
                self.client = None
            self._auth_state = {"status": "disconnected", "error": None}

    async def _get_client(self) -> TelegramClient:
        if not self.configured:
            raise RuntimeError("Telegram API ID та API hash ще не налаштовані")
        if self.client is None:
            self.session_path.parent.mkdir(parents=True, exist_ok=True)
            self.client = TelegramClient(
                str(self.session_path),
                int(self.api_id),
                str(self.api_hash),
                device_model="TG AI Analyst",
                app_version="0.1.0",
                lang_code="uk",
                system_lang_code="uk",
            )
        if not self.client.is_connected():
            await self.client.connect()
        return self.client

    async def status(self) -> dict[str, Any]:
        if not self.configured:
            return {"configured": False, "status": "not_configured", "user": None}
        try:
            client = await self._get_client()
            if await client.is_user_authorized():
                me = await client.get_me()
                self._auth_state = {
                    "status": "authorized",
                    "error": None,
                    "user": self._entity_summary(me),
                }
        except Exception as exc:
            self._auth_state = {"status": "error", "error": str(exc), "user": None}
        return {"configured": True, **self._auth_state}

    async def start_qr_login(self) -> dict[str, Any]:
        async with self._lock:
            client = await self._get_client()
            if await client.is_user_authorized():
                return await self.status()
            if self._qr_task and not self._qr_task.done():
                self._qr_task.cancel()
            qr_login = await client.qr_login()
            qr_image = qrcode.make(qr_login.url)
            buffer = BytesIO()
            qr_image.save(buffer, format="PNG")
            data_url = "data:image/png;base64," + base64.b64encode(
                buffer.getvalue()
            ).decode("ascii")
            self._auth_state = {
                "status": "waiting_for_scan",
                "error": None,
                "qr_data_url": data_url,
                "expires_at": qr_login.expires.isoformat()
                if qr_login.expires
                else None,
                "user": None,
            }
            self._qr_task = asyncio.create_task(self._wait_for_qr(qr_login))
            return {"configured": True, **self._auth_state}

    async def _wait_for_qr(self, qr_login: Any) -> None:
        try:
            timeout = 60
            if qr_login.expires:
                expiry = qr_login.expires
                if expiry.tzinfo is None:
                    expiry = expiry.replace(tzinfo=timezone.utc)
                timeout = max(1, int((expiry - datetime.now(timezone.utc)).total_seconds()))
            await asyncio.wait_for(qr_login.wait(), timeout=timeout)
            await self.status()
        except errors.SessionPasswordNeededError:
            self._auth_state = {
                "status": "password_required",
                "error": None,
                "user": None,
            }
        except (asyncio.TimeoutError, errors.AuthTokenExpiredError):
            self._auth_state = {
                "status": "qr_expired",
                "error": "QR-код протерміновано. Створіть новий.",
                "user": None,
            }
        except asyncio.CancelledError:
            return
        except Exception as exc:
            self._auth_state = {"status": "error", "error": str(exc), "user": None}

    async def submit_password(self, password: str) -> dict[str, Any]:
        client = await self._get_client()
        await client.sign_in(password=password)
        return await self.status()

    async def logout(self) -> None:
        async with self._lock:
            if self._qr_task and not self._qr_task.done():
                self._qr_task.cancel()
            if self.client:
                if await self.client.is_user_authorized():
                    await self.client.log_out()
                elif self.client.is_connected():
                    await self.client.disconnect()
            self.client = None
            self._auth_state = {"status": "disconnected", "error": None, "user": None}

    async def require_authorized(self) -> TelegramClient:
        client = await self._get_client()
        if not await client.is_user_authorized():
            raise RuntimeError("Спершу авторизуйтесь у Telegram")
        return client

    async def list_dialogs(self, query: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        client = await self.require_authorized()
        result: list[dict[str, Any]] = []
        needle = query.casefold() if query else None
        async for dialog in client.iter_dialogs(limit=200 if needle else limit):
            title = dialog.name or "Без назви"
            username = getattr(dialog.entity, "username", None)
            haystack = f"{title} {username or ''} {dialog.id}".casefold()
            if needle and needle not in haystack:
                continue
            result.append(
                {
                    "id": dialog.id,
                    "title": title,
                    "username": username,
                    "kind": type(dialog.entity).__name__.lower(),
                }
            )
            if len(result) >= limit:
                break
        return result

    async def import_messages(
        self, request: ImportInput
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        client = await self.require_authorized()
        entity = await client.get_entity(self._normalize_entity(request.chat))
        sender_entity = (
            await client.get_entity(self._normalize_entity(request.sender))
            if request.sender
            else None
        )
        date_to = self._as_utc(request.date_to)
        date_from = self._as_utc(request.date_from)
        messages: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {}
        if date_to:
            kwargs["offset_date"] = date_to
        if sender_entity:
            kwargs["from_user"] = sender_entity

        async for message in client.iter_messages(entity, **kwargs):
            message_date = self._as_utc(message.date)
            if date_to and message_date and message_date > date_to:
                continue
            if date_from and message_date and message_date < date_from:
                break
            sender = await message.get_sender()
            messages.append(self._message_summary(message, entity, sender))
            if len(messages) >= request.count:
                break

        chat = await self._entity_identity(client, entity)
        return chat, messages

    async def chat_identity(self, chat: str | int) -> dict[str, Any]:
        client = await self.require_authorized()
        entity = await client.get_entity(
            self._normalize_entity(str(chat))
        )
        return await self._entity_identity(client, entity)

    async def _entity_identity(
        self,
        client: TelegramClient,
        entity: Any,
    ) -> dict[str, Any]:
        identity = self._entity_summary(entity)
        try:
            photo = await client.download_profile_photo(
                entity,
                file=bytes,
                download_big=False,
            )
            if photo:
                identity["avatar_data_url"] = (
                    "data:image/jpeg;base64,"
                    + base64.b64encode(photo).decode("ascii")
                )
        except Exception:
            identity["avatar_data_url"] = None
        return identity

    @staticmethod
    def _normalize_entity(value: str | None) -> str | int:
        if value is None:
            raise ValueError("Порожній ідентифікатор")
        value = value.strip()
        for prefix in ("https://t.me/", "http://t.me/", "t.me/"):
            if value.startswith(prefix):
                value = value[len(prefix) :]
                parts = value.split("/")
                if len(parts) >= 2 and parts[0] == "c" and parts[1].isdigit():
                    return int(f"-100{parts[1]}")
                value = parts[0]
        if value.startswith("@"):
            value = value[1:]
        if value.lstrip("-").isdigit():
            return int(value)
        return value

    @staticmethod
    def _as_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    @classmethod
    def _entity_summary(cls, entity: Any) -> dict[str, Any]:
        if isinstance(entity, User):
            title = " ".join(filter(None, [entity.first_name, entity.last_name])) or "User"
        else:
            title = getattr(entity, "title", None) or getattr(entity, "username", None) or "Chat"
        return {
            "id": entity.id,
            "title": title,
            "username": getattr(entity, "username", None),
            "kind": (
                "user" if isinstance(entity, User) else
                "channel" if isinstance(entity, Channel) else
                "chat" if isinstance(entity, Chat) else
                type(entity).__name__.lower()
            ),
        }

    @classmethod
    def _message_summary(cls, message: Any, entity: Any, sender: Any) -> dict[str, Any]:
        sender_summary = cls._entity_summary(sender) if sender else {}
        username = getattr(entity, "username", None)
        link = (
            f"https://t.me/{username}/{message.id}"
            if username
            else None
        )
        media_type = type(message.media).__name__ if message.media else None
        return {
            "telegram_message_id": message.id,
            "chat_id": entity.id,
            "date": cls._as_utc(message.date).isoformat(),
            "sender_id": getattr(sender, "id", None),
            "sender_name": sender_summary.get("title"),
            "sender_username": getattr(sender, "username", None),
            "text": message.message or "",
            "reply_to_message_id": getattr(message, "reply_to_msg_id", None),
            "views": getattr(message, "views", None),
            "forwards": getattr(message, "forwards", None),
            "has_media": bool(message.media),
            "media_type": media_type,
            "link": link,
            "raw": {
                "post": bool(getattr(message, "post", False)),
                "out": bool(getattr(message, "out", False)),
                "mentioned": bool(getattr(message, "mentioned", False)),
            },
        }
