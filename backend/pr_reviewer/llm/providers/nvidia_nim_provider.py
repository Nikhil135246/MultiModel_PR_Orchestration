"""
NVIDIA NIM provider — GPU-accelerated inference via NVIDIA's hosted API.

Uses the OpenAI-compatible chat/completions endpoint at
https://integrate.api.nvidia.com/v1.

NVIDIA NIM has a strict RPM limit (~40 req/min per key), so every call
must pass through the external RateLimiter before reaching this provider.
The limiter is injected by the orchestrator at startup.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

import httpx

from .base import BaseProvider, LLMRequest, LLMResponse

logger = logging.getLogger("llm.providers.nvidia")


class NvidiaProvider(BaseProvider):
    """Provider for NVIDIA NIM-hosted models (LLaMA, Mixtral, etc.)."""

    name = "nvidia"
    base_url = "https://integrate.api.nvidia.com/v1"

    def __init__(
        self,
        api_key: str,
        key_id: str = "nim_key_1",
        models: Optional[list[str]] = None,
    ):
        self.api_key = api_key
        self.key_id = key_id
        self._models = models or [
            "meta/llama-3.1-70b-instruct",
            "meta/llama-3.1-8b-instruct",
        ]
        self._client: Optional[httpx.AsyncClient] = None

    # ── lifecycle ────────────────────────────────────────────────

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(90.0, connect=10.0),
                limits=httpx.Limits(max_connections=20, max_keepalive_connections=8),
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    # ── core contract ────────────────────────────────────────────

    async def complete(self, request: LLMRequest) -> LLMResponse:
        t0 = time.monotonic()
        client = await self._get_client()

        payload = {
            "model": request.model,
            "messages": request.messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }

        try:
            resp = await client.post(
                "/chat/completions",
                json=payload,
                timeout=request.timeout,
            )
            resp.raise_for_status()
            data = resp.json()

            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            latency = (time.monotonic() - t0) * 1000

            logger.info(
                "nvidia_complete",
                extra={
                    "key_id": self.key_id,
                    "model": request.model,
                    "tokens": usage.get("total_tokens", 0),
                    "latency_ms": round(latency, 1),
                },
            )

            return LLMResponse(
                content=content,
                provider=f"{self.name}:{self.key_id}",
                model=request.model,
                tokens_used=usage.get("total_tokens", 0),
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
                latency_ms=latency,
                finish_reason=data["choices"][0].get("finish_reason", "stop"),
                task_id=request.task_id,
            )

        except httpx.HTTPStatusError as e:
            body = e.response.text[:500] if e.response else ""
            status = e.response.status_code
            logger.error("nvidia_http_error status=%s body=%s", status, body)

            # 410 = model permanently EOL — fail fast, no retry
            if status == 410:
                logger.error(
                    "nvidia_model_eol model=%s — remove it from NVIDIA_MODELS in .env",
                    request.model,
                )
                return LLMResponse.from_error(
                    provider=f"{self.name}:{self.key_id}",
                    model=request.model,
                    error=f"Model EOL (410) — {request.model} is no longer available. Remove from NVIDIA_MODELS.",
                    task_id=request.task_id,
                )

            # 429 RPM exhaustion — raise so with_retry fires backoff
            if status == 429:
                raise RuntimeError(f"NVIDIA 429 rate limit: {body}")

            return LLMResponse.from_error(
                provider=f"{self.name}:{self.key_id}",
                model=request.model,
                error=f"HTTP {status}: {body}",
                task_id=request.task_id,
            )

        except (httpx.TimeoutException, httpx.ConnectError) as e:
            logger.error("nvidia_connection_error error=%s", e)
            return LLMResponse.from_error(
                provider=f"{self.name}:{self.key_id}",
                model=request.model,
                error=f"Connection error: {e}",
                task_id=request.task_id,
            )

    def is_available(self) -> bool:
        return bool(self.api_key)

    def supported_models(self) -> list[str]:
        return list(self._models)
