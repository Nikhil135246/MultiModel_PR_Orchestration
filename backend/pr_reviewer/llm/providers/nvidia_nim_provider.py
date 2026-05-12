"""
NVIDIA NIM provider — GPU-accelerated inference via NVIDIA's hosted API.

Uses the OpenAI-compatible chat/completions endpoint at
https://integrate.api.nvidia.com/v1.

NVIDIA NIM has a strict RPM limit (~40 req/min per key), so every call
must pass through the external RateLimiter before reaching this provider.
The limiter is injected by the orchestrator at startup.
"""

from __future__ import annotations

import asyncio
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
        self._client_lock = asyncio.Lock()

    # ── lifecycle ────────────────────────────────────────────────

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            async with self._client_lock:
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

            if not isinstance(data, dict):
                logger.error("nvidia_invalid_response type=%s", type(data).__name__)
                return LLMResponse.from_error(
                    provider=f"{self.name}:{self.key_id}",
                    model=request.model,
                    error="Invalid response: expected JSON object",
                    task_id=request.task_id,
                )

            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                logger.error("nvidia_invalid_response missing choices")
                return LLMResponse.from_error(
                    provider=f"{self.name}:{self.key_id}",
                    model=request.model,
                    error="Invalid response: missing choices",
                    task_id=request.task_id,
                )

            choice = choices[0]
            message = choice.get("message", {}) if isinstance(choice, dict) else {}
            content = message.get("content", "") if isinstance(message, dict) else ""
            finish_reason = choice.get("finish_reason", "stop") if isinstance(choice, dict) else "stop"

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
                finish_reason=finish_reason,
                task_id=request.task_id,
            )

        except httpx.HTTPStatusError as e:
            status = e.response.status_code
            provider_id = f"{self.name}:{self.key_id}"
            logger.error(
                "nvidia_http_error provider=%s model=%s status=%s",
                provider_id,
                request.model,
                status,
            )

            # 410 = model permanently EOL — fail fast, no retry
            if status == 410:
                logger.error(
                    "nvidia_model_eol model=%s — remove it from NVIDIA_MODELS in .env",
                    request.model,
                )
                return LLMResponse.from_error(
                    provider=provider_id,
                    model=request.model,
                    error=f"Model EOL (410) — {request.model} is no longer available. Remove from NVIDIA_MODELS.",
                    task_id=request.task_id,
                )

            # 429 RPM exhaustion — parse wait time then raise so with_retry fires backoff
            if status == 429:
                # Prefer Retry-After header; fall back to JSON body field
                retry_after = e.response.headers.get("Retry-After", "")
                wait_secs: int = 60  # default
                if retry_after.isdigit():
                    wait_secs = int(retry_after)
                else:
                    try:
                        err_body = e.response.json()
                        wait_secs = int(err_body.get("retry_after_seconds", wait_secs))
                    except Exception:
                        pass
                raise RuntimeError(
                    f"NVIDIA 429 rate limit: provider={provider_id} model={request.model}"
                    f" status={status} wait={wait_secs}"
                ) from e

            return LLMResponse.from_error(
                provider=provider_id,
                model=request.model,
                error=f"HTTP {status} from {provider_id} (model={request.model})",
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
