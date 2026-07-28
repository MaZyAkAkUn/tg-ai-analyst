import asyncio

import httpx
import pytest

from app.openrouter_service import OpenRouterError, OpenRouterService


def test_models_preserve_provider_limits_and_resolve_variant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def get(self, request_url, **_kwargs):
            return httpx.Response(
                200,
                request=httpx.Request("GET", request_url),
                json={
                    "data": [
                        {
                            "id": "openai/gpt-oss-120b",
                            "name": "gpt-oss",
                            "context_length": 131_072,
                            "top_provider": {
                                "context_length": 131_072,
                                "max_completion_tokens": 65_536,
                            },
                            "architecture": {"tokenizer": "GPT"},
                            "supported_parameters": ["max_tokens"],
                            "default_parameters": {},
                            "pricing": {
                                "prompt": "0.000001",
                                "completion": "0.000002",
                            },
                        }
                    ]
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    service = OpenRouterService("https://openrouter.test", "key")

    limits = asyncio.run(
        service.resolve_model_limits(
            model="openai/gpt-oss-120b:nitro",
            requested_max_tokens=100_000,
        )
    )

    assert limits["available"] is True
    assert limits["catalog_model_id"] == "openai/gpt-oss-120b"
    assert limits["context_length"] == 131_072
    assert limits["max_completion_tokens"] == 65_536
    assert limits["effective_max_tokens"] == 65_536
    assert limits["max_input_tokens"] > 60_000
    assert limits["clamped"] is True
    assert service.estimate_cost(
        model="openai/gpt-oss-120b:nitro",
        input_tokens=1_000,
        output_tokens=500,
    ) == pytest.approx(0.002)


def test_complete_ignores_environment_proxy_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: dict[str, object] = {}

    class FakeClient:
        def __init__(self, **kwargs):
            observed.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, *_args, **_kwargs):
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "ok"}}],
                    "usage": {"total_tokens": 3},
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    service = OpenRouterService("https://openrouter.test", "key")

    result, usage = asyncio.run(
        service.complete(
            model="test/model",
            system_prompt="system",
            prompt="prompt",
            temperature=0.2,
            max_tokens=100,
        )
    )

    assert observed["trust_env"] is False
    assert result == "ok"
    assert usage == {"total_tokens": 3}


def test_complete_sends_structured_output_and_requires_parameters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: dict[str, object] = {}

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, *_args, **kwargs):
            observed.update(kwargs["json"])
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "{}"}}]},
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    service = OpenRouterService("https://openrouter.test", "key")
    asyncio.run(
        service.complete(
            model="test/model",
            system_prompt="system",
            prompt="prompt",
            temperature=0.1,
            max_tokens=100,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "result", "schema": {}},
            },
            require_parameters=True,
        )
    )
    assert observed["response_format"]["type"] == "json_schema"
    assert observed["provider"] == {"require_parameters": True}


def test_complete_rejects_length_truncated_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, *_args, **_kwargs):
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "length",
                            "message": {"content": '{"findings": ['},
                        }
                    ],
                    "usage": {"completion_tokens": 32_000},
                },
            )

    monkeypatch.setattr(httpx, "AsyncClient", FakeClient)
    service = OpenRouterService("https://openrouter.test", "key")

    with pytest.raises(OpenRouterError) as error:
        asyncio.run(
            service.complete(
                model="test/model",
                system_prompt="system",
                prompt="prompt",
                temperature=0.1,
                max_tokens=32_000,
                response_format={"type": "json_schema"},
            )
        )

    assert error.value.status_code == 422
    assert "32000 токенів" in str(error.value)
    assert "відповідь неповна" in str(error.value).lower()


def test_connect_error_becomes_actionable_gateway_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, request_url, **_kwargs):
            request = httpx.Request("POST", request_url)
            raise httpx.ConnectError("connection failed", request=request)

    monkeypatch.setattr(httpx, "AsyncClient", FailingClient)
    service = OpenRouterService("https://openrouter.test", "key")

    with pytest.raises(OpenRouterError) as error:
        asyncio.run(
            service.complete(
                model="test/model",
                system_prompt="system",
                prompt="prompt",
                temperature=0.2,
                max_tokens=100,
            )
        )

    assert error.value.status_code == 502
    assert "Перевірте інтернет" in str(error.value)


def test_auth_error_preserves_useful_status() -> None:
    request = httpx.Request("POST", "https://openrouter.test/chat/completions")
    response = httpx.Response(
        401,
        request=request,
        json={"error": {"message": "invalid key"}},
    )

    with pytest.raises(OpenRouterError) as error:
        OpenRouterService._raise_for_status(response)

    assert error.value.status_code == 401
    assert "відхилив API key" in str(error.value)
