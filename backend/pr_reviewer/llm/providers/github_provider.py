"""
GitHub Models provider — Azure-hosted inference via GitHub Marketplace tokens.

Uses the OpenAI-compatible chat/completions endpoint at
https://models.inference.ai.azure.com.

GitHub imposes no hard RPM limit for marketplace tokens, so we only
apply a concurrency semaphore (configured externally by the limiter).
"""

from __future__ import annotations

import logging
import time
from typing import Optional

import httpx

from .base import BaseProvider, LLMRequest, LLMResponse

logger = logging.getLogger("llm.providers.github")


class GitHubProvider(BaseProvider):
    """Provider for GitHub-hosted models (GPT-4o, GPT-4o-mini, etc.)."""

    name = "github"
    base_url = "https://models.inference.ai.azure.com"

    def __init__(
        self,
        api_key: str,
        key_id: str = "gh_key_1",
        models: Optional[list[str]] = None,
    ):
        self.api_key = api_key
        self.key_id = key_id
        self._models = models or ["gpt-4o", "gpt-4o-mini"]
        self._client: Optional[httpx.AsyncClient] = None

    # ── lifecycle ────────────────────────────────────────────────

    async def _get_client(self) -> httpx.AsyncClient:
        """Lazy-init a shared async client with connection pooling."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                timeout=httpx.Timeout(90.0, connect=10.0),
                limits=httpx.Limits(max_connections=30, max_keepalive_connections=10),
            )
        return self._client

    async def close(self) -> None:
        """Gracefully close the underlying HTTP client."""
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

            # Some newer models (e.g. gpt-5) reject max_tokens and require
            # max_completion_tokens — auto-retry with the correct param.
            if resp.status_code == 400 and "max_tokens" in resp.text:
                payload2 = {k: v for k, v in payload.items() if k != "max_tokens"}
                payload2["max_completion_tokens"] = request.max_tokens
                logger.warning(
                    "github_max_tokens_fallback model=%s retrying with max_completion_tokens",
                    request.model,
                )
                resp = await client.post(
                    "/chat/completions",
                    json=payload2,
                    timeout=request.timeout,
                )

            resp.raise_for_status()
            data = resp.json()

            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            latency = (time.monotonic() - t0) * 1000

            logger.info(
                "github_complete",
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
            latency = (time.monotonic() - t0) * 1000
            body = e.response.text[:500] if e.response else ""
            logger.error("github_http_error status=%s body=%s", e.response.status_code, body)

            # 429 UserConcurrentRequests — raise so with_retry fires backoff
            if e.response.status_code == 429:
                raise RuntimeError(f"GitHub 429 rate limit: {body}")

            return LLMResponse.from_error(
                provider=f"{self.name}:{self.key_id}",
                model=request.model,
                error=f"HTTP {e.response.status_code}: {body}",
                task_id=request.task_id,
            )

        except (httpx.TimeoutException, httpx.ConnectError) as e:
            latency = (time.monotonic() - t0) * 1000
            logger.error("github_connection_error error=%s latency_ms=%.1f", e, latency)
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
