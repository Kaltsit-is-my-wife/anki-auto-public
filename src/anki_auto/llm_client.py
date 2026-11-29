"""OpenAI-compatible LLM client with retries, JSON extraction, and an offline mock."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

from .config import Settings
from .models import LLMUsage

RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504}
MAX_TOKENS_CEILING = 24000


class LLMError(Exception):
    """Base class for LLM failures."""


class LLMConfigurationError(LLMError):
    """Missing or invalid configuration; abort the batch."""


class LLMAuthError(LLMError):
    """Authentication failed; abort the batch."""


class LLMResponseError(LLMError):
    """A single call failed after retries."""


@dataclass
class LLMResponse:
    content: str
    data: dict[str, Any]
    usage: LLMUsage
    attempts: int


class LLMClient(Protocol):
    def chat_json(self, system: str, user: str) -> LLMResponse: ...


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the first JSON object from a model response."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("响应中没有 JSON 对象")
    data = json.loads(cleaned[start : end + 1])
    if not isinstance(data, dict):
        raise TypeError("响应 JSON 不是对象")
    return data


def load_prompt(path: Path) -> str:
    if not path.exists():
        raise LLMConfigurationError(f"提示词文件不存在：{path}")
    return path.read_text(encoding="utf-8")


class OpenAICompatibleClient:
    """Small OpenAI-compatible chat client; works with DeepSeek and Ollama."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        max_retries: int = 2,
        max_tokens: int = 1000,
        temperature: float = 0.0,
        json_mode: bool = True,
        transport: httpx.BaseTransport | None = None,
        sleep_func: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.json_mode = json_mode
        self._sleep = sleep_func
        self._client = httpx.Client(timeout=timeout, transport=transport)

    @property
    def url(self) -> str:
        return f"{self.base_url}/chat/completions"

    def close(self) -> None:
        self._client.close()

    def _request(
        self, system: str, user: str, json_mode: bool, max_tokens: int
    ) -> httpx.Response:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature,
            "max_tokens": max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        return self._client.post(self.url, headers=headers, json=payload)

    def chat_json(self, system: str, user: str) -> LLMResponse:
        json_mode = self.json_mode
        max_tokens = self.max_tokens
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 2):
            try:
                response = self._request(system, user, json_mode, max_tokens)
                if response.status_code == 400 and json_mode:
                    # Some compatible endpoints reject response_format; retry without it.
                    json_mode = False
                    continue
                if response.status_code in (401, 403):
                    raise LLMAuthError(
                        f"LLM 认证失败（HTTP {response.status_code}），请检查 LLM_API_KEY"
                    )
                if response.status_code >= 400:
                    body = response.text[:300]
                    if response.status_code in RETRYABLE_STATUS and attempt <= self.max_retries:
                        last_error = LLMResponseError(
                            f"HTTP {response.status_code}: {body}"
                        )
                        self._sleep(min(2 ** (attempt - 1), 5))
                        continue
                    raise LLMResponseError(f"HTTP {response.status_code}: {body}")

                data = response.json()
                choice = data["choices"][0]
                content = choice["message"]["content"]
                finish_reason = choice.get("finish_reason")
                if finish_reason == "length" and not (content or "").strip():
                    if max_tokens < MAX_TOKENS_CEILING and attempt <= self.max_retries:
                        max_tokens = min(max_tokens * 2, MAX_TOKENS_CEILING)
                        self.max_tokens = max_tokens
                        last_error = LLMResponseError(
                            "LLM 响应被 max_tokens 截断，content 为空"
                        )
                        continue
                    raise LLMResponseError(
                        "LLM 响应被 max_tokens 截断，content 为空；"
                        f"已提高到 {max_tokens}，请提高 LLM_MAX_TOKENS"
                    )
                try:
                    parsed = extract_json_object(content)
                except ValueError:
                    if (
                        finish_reason == "length"
                        and max_tokens < MAX_TOKENS_CEILING
                        and attempt <= self.max_retries
                    ):
                        max_tokens = min(max_tokens * 2, MAX_TOKENS_CEILING)
                        self.max_tokens = max_tokens
                        last_error = LLMResponseError(
                            "LLM 响应被 max_tokens 截断，JSON 不完整"
                        )
                        continue
                    raise
                usage_raw = data.get("usage") or {}
                usage = LLMUsage(
                    prompt_tokens=int(usage_raw.get("prompt_tokens") or 0),
                    completion_tokens=int(usage_raw.get("completion_tokens") or 0),
                    total_tokens=int(usage_raw.get("total_tokens") or 0),
                )
                return LLMResponse(
                    content=content, data=parsed, usage=usage, attempts=attempt
                )
            except LLMAuthError:
                raise
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt <= self.max_retries:
                    self._sleep(min(2 ** (attempt - 1), 5))
                    continue
                raise LLMResponseError(f"LLM 请求失败：{exc}") from exc
            except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt <= self.max_retries:
                    self._sleep(min(2 ** (attempt - 1), 5))
                    continue
                raise LLMResponseError(f"LLM 响应无法解析：{exc}") from exc

        raise LLMResponseError(f"LLM 调用失败：{last_error}")


class MockLLMClient:
    """Offline client for tests and dry runs.

    `responses` maps a word to a decision dict or raw response string. A callable
    receives the parsed input payload and returns a decision dict or string.
    """

    def __init__(
        self,
        responses: dict[str, dict[str, Any] | str] | Callable[[dict[str, Any]], dict[str, Any] | str],
        *,
        default: dict[str, Any] | str | None = None,
        usage: LLMUsage | None = None,
    ) -> None:
        self.responses = responses
        self.default = default
        self.usage = usage or LLMUsage()
        self.calls: list[dict[str, str]] = []

    def chat_json(self, system: str, user: str) -> LLMResponse:
        self.calls.append({"system": system, "user": user})
        payload = extract_json_object(user)
        word = str(payload.get("word") or "")

        if callable(self.responses):
            value = self.responses(payload)
        else:
            value = self.responses.get(word, self.default)
        if value is None:
            raise LLMResponseError(f"MockLLMClient 没有为 {word!r} 配置响应")

        if isinstance(value, str):
            content = value
            data = extract_json_object(content)
        else:
            data = value
            content = json.dumps(data, ensure_ascii=False)
        return LLMResponse(
            content=content,
            data=data,
            usage=self.usage.model_copy(deep=True),
            attempts=1,
        )


def build_client(settings: Settings) -> OpenAICompatibleClient:
    if not settings.llm_api_key:
        raise LLMConfigurationError(
            "缺少 LLM_API_KEY。请从 .env.example 复制 .env 并填入密钥，然后重试。"
        )
    return OpenAICompatibleClient(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key,
        model=settings.llm_model,
        timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
        max_tokens=settings.llm_max_tokens,
        temperature=settings.llm_temperature,
        json_mode=settings.llm_json_mode,
    )
