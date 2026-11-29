from __future__ import annotations

import json

import httpx
import pytest

from anki_auto.config import Settings
from anki_auto.llm_client import (
    LLMAuthError,
    LLMConfigurationError,
    MockLLMClient,
    OpenAICompatibleClient,
    build_client,
    extract_json_object,
)


def test_extract_json_object_plain():
    assert extract_json_object('{"a": 1}') == {"a": 1}


def test_extract_json_object_code_fence():
    text = '```json\n{"a": 1, "b": "中文"}\n```'
    assert extract_json_object(text) == {"a": 1, "b": "中文"}


def test_extract_json_object_with_prefix():
    text = '输入：\n{"word": "alpha"}'
    assert extract_json_object(text) == {"word": "alpha"}


def test_mock_client_returns_configured_decision():
    response = {"word": "alpha", "recommendation": "defer"}
    client = MockLLMClient({"alpha": response})
    result = client.chat_json("system", '{"word": "alpha"}')
    assert result.data == response
    assert result.usage.total_tokens == 0
    assert len(client.calls) == 1


def test_mock_client_callable():
    def responder(payload):
        return {"word": payload["word"], "recommendation": "defer"}

    client = MockLLMClient(responder)
    result = client.chat_json("system", '{"word": "beta"}')
    assert result.data["word"] == "beta"


def test_openai_client_success_with_mock_transport():
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        assert request.headers["Authorization"] == "Bearer test-key"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"word": "alpha", "recommendation": "defer"}'
                        }
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 5,
                    "total_tokens": 15,
                },
            },
        )

    client = OpenAICompatibleClient(
        base_url="https://example.test",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
        sleep_func=lambda _: None,
    )
    result = client.chat_json("system", '{"word": "alpha"}')
    client.close()

    assert result.data["recommendation"] == "defer"
    assert result.usage.total_tokens == 15
    assert result.attempts == 1
    assert seen[0]["model"] == "test-model"
    assert seen[0]["response_format"] == {"type": "json_object"}


def test_openai_client_retries_invalid_json():
    calls = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        content = "not json" if calls["count"] == 1 else '{"word": "alpha"}'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = OpenAICompatibleClient(
        base_url="https://example.test",
        api_key="test-key",
        model="test-model",
        max_retries=1,
        transport=httpx.MockTransport(handler),
        sleep_func=lambda _: None,
    )
    result = client.chat_json("system", "input")
    client.close()

    assert result.attempts == 2
    assert result.data == {"word": "alpha"}


def test_openai_client_escalates_max_tokens_on_empty_length():
    seen: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body["max_tokens"])
        if len(seen) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": ""}, "finish_reason": "length"}
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"word": "alpha"}'}}]},
        )

    client = OpenAICompatibleClient(
        base_url="https://example.test",
        api_key="test-key",
        model="test-model",
        max_tokens=1000,
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleep_func=lambda _: None,
    )
    result = client.chat_json("system", "input")
    client.close()

    assert seen == [1000, 2000]
    assert result.attempts == 2
    assert client.max_tokens == 2000


def test_openai_client_escalates_on_partial_json_length():
    seen: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body["max_tokens"])
        if len(seen) == 1:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": '{"word": "alpha",'},
                            "finish_reason": "length",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"word": "alpha"}'}}]},
        )

    client = OpenAICompatibleClient(
        base_url="https://example.test",
        api_key="test-key",
        model="test-model",
        max_tokens=1000,
        max_retries=2,
        transport=httpx.MockTransport(handler),
        sleep_func=lambda _: None,
    )
    result = client.chat_json("system", "input")
    client.close()

    assert seen == [1000, 2000]
    assert result.attempts == 2
    assert result.data == {"word": "alpha"}


def test_openai_client_auth_error_does_not_retry():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    client = OpenAICompatibleClient(
        base_url="https://example.test",
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
        sleep_func=lambda _: None,
    )
    with pytest.raises(LLMAuthError):
        client.chat_json("system", "input")
    client.close()


def test_build_client_requires_api_key():
    settings = Settings(project_root=".", llm_api_key="")
    with pytest.raises(LLMConfigurationError):
        build_client(settings)
