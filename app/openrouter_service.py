from __future__ import annotations

from math import ceil
from typing import Any

import httpx


class OpenRouterError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


class OpenRouterService:
    _ROUTING_VARIANTS = {
        "free",
        "nitro",
        "floor",
        "thinking",
        "extended",
        "online",
    }

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        *,
        trust_env: bool = False,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.trust_env = trust_env
        self.model_catalog: dict[str, dict[str, Any]] = {}

    def configure(self, api_key: str) -> None:
        self.api_key = api_key

    def _headers(self) -> dict[str, str]:
        if not self.api_key:
            raise OpenRouterError("OpenRouter API key ще не налаштований", 400)
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://127.0.0.1:8000",
            "X-OpenRouter-Title": "TG AI Analyst",
        }

    async def models(self) -> list[dict[str, Any]]:
        try:
            async with httpx.AsyncClient(
                timeout=30,
                trust_env=self.trust_env,
            ) as client:
                response = await client.get(
                    f"{self.base_url}/models",
                    headers=self._headers(),
                )
                self._raise_for_status(response)
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise OpenRouterError(
                "OpenRouter не відповів за 30 секунд. Перевірте мережу або proxy.",
                504,
            ) from exc
        except httpx.ConnectError as exc:
            raise OpenRouterError(
                "Не вдалося підключитися до OpenRouter. Перевірте інтернет, "
                "firewall або налаштування proxy.",
                502,
            ) from exc
        models = [
            {
                "id": item.get("id"),
                "name": item.get("name") or item.get("id"),
                "context_length": item.get("context_length"),
                "top_provider": item.get("top_provider") or {},
                "architecture": item.get("architecture") or {},
                "supported_parameters": item.get("supported_parameters") or [],
                "default_parameters": item.get("default_parameters") or {},
                "per_request_limits": item.get("per_request_limits"),
                "pricing": item.get("pricing") or {},
            }
            for item in payload.get("data", [])
        ]
        self.model_catalog = {
            item["id"]: item for item in models if item.get("id")
        }
        return models

    @classmethod
    def _catalog_model_id(cls, model: str) -> str:
        base, separator, suffix = model.rpartition(":")
        if separator and suffix.lower() in cls._ROUTING_VARIANTS:
            return base
        return model

    def model_metadata(self, model: str) -> dict[str, Any] | None:
        return (
            self.model_catalog.get(model)
            or self.model_catalog.get(self._catalog_model_id(model))
        )

    async def resolve_model_limits(
        self,
        *,
        model: str,
        requested_max_tokens: int,
    ) -> dict[str, Any]:
        if not self.model_catalog:
            await self.models()
        metadata = self.model_metadata(model)
        if not metadata:
            return {
                "available": False,
                "model": model,
                "catalog_model_id": self._catalog_model_id(model),
                "context_length": None,
                "max_completion_tokens": None,
                "max_input_tokens": None,
                "effective_max_tokens": requested_max_tokens,
                "requested_max_tokens": requested_max_tokens,
                "safety_margin_tokens": None,
                "clamped": False,
            }

        top_provider = metadata.get("top_provider") or {}
        context_length = self._positive_int(
            top_provider.get("context_length")
            or metadata.get("context_length")
        )
        max_completion_tokens = self._positive_int(
            top_provider.get("max_completion_tokens")
        )
        effective_max_tokens = requested_max_tokens
        safety_margin_tokens = None
        max_input_tokens = None

        if context_length:
            # Tokenization differs across providers. Keep a small guard band for
            # chat wrappers and estimation drift instead of filling 100%.
            safety_margin_tokens = max(
                512,
                min(4_096, ceil(context_length * 0.02)),
            )
            max_output_by_context = max(
                64,
                context_length - safety_margin_tokens - 1_024,
            )
            effective_max_tokens = min(
                effective_max_tokens,
                max_output_by_context,
            )
        if max_completion_tokens:
            effective_max_tokens = min(
                effective_max_tokens,
                max_completion_tokens,
            )
        if context_length:
            max_input_tokens = max(
                0,
                context_length
                - effective_max_tokens
                - (safety_margin_tokens or 0),
            )

        return {
            "available": True,
            "model": model,
            "catalog_model_id": metadata.get("id"),
            "context_length": context_length,
            "max_completion_tokens": max_completion_tokens,
            "max_input_tokens": max_input_tokens,
            "effective_max_tokens": effective_max_tokens,
            "requested_max_tokens": requested_max_tokens,
            "safety_margin_tokens": safety_margin_tokens,
            "clamped": effective_max_tokens != requested_max_tokens,
            "supported_parameters": metadata.get("supported_parameters") or [],
        }

    @staticmethod
    def _positive_int(value: Any) -> int | None:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    def estimate_cost(
        self,
        *,
        model: str,
        input_tokens: int,
        output_tokens: int,
    ) -> float | None:
        pricing = (self.model_metadata(model) or {}).get("pricing") or {}
        try:
            prompt_price = float(pricing["prompt"])
            completion_price = float(pricing["completion"])
        except (KeyError, TypeError, ValueError):
            return None
        return input_tokens * prompt_price + output_tokens * completion_price

    async def complete(
        self,
        *,
        model: str,
        system_prompt: str,
        prompt: str,
        temperature: float,
        max_tokens: int,
        response_format: dict[str, Any] | None = None,
        require_parameters: bool = False,
    ) -> tuple[str, dict[str, Any] | None]:
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            payload["response_format"] = response_format
        if require_parameters:
            payload["provider"] = {"require_parameters": True}
        try:
            async with httpx.AsyncClient(
                timeout=180,
                trust_env=self.trust_env,
            ) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=payload,
                )
                self._raise_for_status(response)
                body = response.json()
        except httpx.TimeoutException as exc:
            raise OpenRouterError(
                "Модель не відповіла за 180 секунд. Спробуйте менший корпус "
                "або іншу модель.",
                504,
            ) from exc
        except httpx.ConnectError as exc:
            raise OpenRouterError(
                "Не вдалося підключитися до OpenRouter. Перевірте інтернет, "
                "firewall або налаштування proxy.",
                502,
            ) from exc
        choices = body.get("choices") or []
        if not choices:
            raise OpenRouterError("OpenRouter повернув відповідь без choices")
        choice = choices[0]
        finish_reason = choice.get("finish_reason")
        if finish_reason == "length":
            completion_tokens = (body.get("usage") or {}).get(
                "completion_tokens"
            )
            used = (
                f" після {completion_tokens} токенів"
                if completion_tokens
                else ""
            )
            raise OpenRouterError(
                "Модель зупинила генерацію через ліміт довжини"
                f"{used}. Відповідь неповна, тому її не можна зберегти як "
                "валідний звіт. Зменште корпус або кількість очікуваних "
                f"знахідок; підвищення ліміту понад {max_tokens} токенів "
                "зазвичай лише збільшує вартість.",
                422,
            )
        if finish_reason == "error":
            error = choice.get("error") or body.get("error") or {}
            detail = error.get("message") if isinstance(error, dict) else error
            raise OpenRouterError(
                f"Модель перервала генерацію: {detail or 'невідома причина'}"
            )
        content = choice.get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "\n".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        if not content:
            error = choice.get("error") or body.get("error")
            raise OpenRouterError(
                f"Модель не повернула текст: {error or 'невідома причина'}"
            )
        return str(content), body.get("usage")

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.is_success:
            return
        try:
            body = response.json()
            detail = body.get("error", body)
            if isinstance(detail, dict):
                detail = detail.get("message") or str(detail)
        except ValueError:
            detail = response.text[:500]
        status_messages = {
            401: "OpenRouter відхилив API key",
            402: "На OpenRouter недостатньо кредитів для цього запиту",
            404: "OpenRouter не знайшов вказану модель або endpoint",
            429: "OpenRouter тимчасово обмежив частоту запитів",
        }
        prefix = status_messages.get(
            response.status_code,
            f"OpenRouter повернув HTTP {response.status_code}",
        )
        public_status = response.status_code if response.status_code in {
            400, 401, 402, 404, 408, 429
        } else 502
        raise OpenRouterError(f"{prefix}: {detail}", public_status)
