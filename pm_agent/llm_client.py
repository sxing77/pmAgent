"""OpenAI-compatible chat completions client."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Optional

import httpx

from .config import ProviderConfig


class LLMError(RuntimeError):
    """Raised when an LLM request fails."""


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str


class OpenAICompatibleClient:
    """Small synchronous client for `/chat/completions` APIs."""

    def __init__(self, timeout: float = 120.0):
        self.timeout = timeout

    def complete(
        self,
        provider: ProviderConfig,
        system_prompt: str,
        prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 4096,
    ) -> LLMResponse:
        payload = {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        headers = {
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        }
        timeout = provider.timeout or self.timeout
        try:
            response = httpx.post(
                f"{provider.base_url.rstrip('/')}/chat/completions",
                headers=headers,
                json=payload,
                timeout=timeout,
            )
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            raise LLMError(f"LLM 调用失败: {exc}") from exc

        try:
            content = data["choices"][0]["message"]["content"]
        except Exception as exc:
            raise LLMError(f"LLM 响应格式异常: {data}") from exc

        return LLMResponse(content=str(content), model=str(provider.model))

    def complete_stream(
        self,
        provider: ProviderConfig,
        system_prompt: str,
        prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 4096,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> LLMResponse:
        payload = {
            "model": provider.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": True,
        }
        headers = {
            "Authorization": f"Bearer {provider.api_key}",
            "Content-Type": "application/json",
        }
        try:
            full_content = ""
            with httpx.Client(timeout=provider.timeout or self.timeout) as client:
                with client.stream(
                    "POST",
                    f"{provider.base_url.rstrip('/')}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if not line.startswith("data: "):
                            continue
                        data = line[6:]
                        if data == "[DONE]":
                            break
                        try:
                            chunk = json.loads(data)
                            delta = chunk["choices"][0]["delta"].get("content", "")
                        except (json.JSONDecodeError, KeyError, IndexError):
                            continue
                        if delta:
                            full_content += delta
                            if on_token:
                                on_token(delta)
        except Exception as exc:
            raise LLMError(f"LLM 调用失败: {exc}") from exc

        return LLMResponse(content=full_content, model=str(provider.model))
