"""
GitHub Models provider — Azure-hosted inference via GitHub Marketplace tokens.

Uses the OpenAI-compatible chat/completions endpoint at
https://models.inference.ai.azure.com.

GitHub imposes no hard RPM limit for marketplace tokens, so we only
apply a concurrency semaphore (configured externally by the limiter).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import Optional

import httpx

from .base import BaseProvider, LLMRequest, LLMResponse


def _sanitize_response(body: str, max_len: int = 200) -> str:
    if not body:
        return ""
    excerpt = body[:max_len]
    excerpt = re.sub(r"(ghp_|gho_|ghu_|ghs_|ghr_|github_pat_)[a-zA-Z0-9_]{20,}", "[REDACTED]", excerpt)
    excerpt = re.sub(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}", "[EMAIL]", excerpt)
    excerpt = re.sub(r"https?://[^/\s]+/([^/]+)/", r"https://\1/[REPO]", excerpt)
    return excerpt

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
        self._client_lock = asyncio.Lock()

    # ── lifecycle ────────────────────────────────────────────────

    async def _get_client(self) -> httpx.AsyncClient:
        """Lazy-init a shared async client with connection pooling."""
        if self._client is not None and not self._client.is_closed:
            return self._client
        async with self._client_lock:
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

            if not isinstance(data, dict):
                logger.error(
                    "github_invalid_response key_id=%s model=%s type=%s",
                    self.key_id,
                    request.model,
                    type(data).__name__,
                )
                return LLMResponse.from_error(
                    provider=f"{self.name}:{self.key_id}",
                    model=request.model,
                    error="Invalid response: expected JSON object",
                    task_id=request.task_id,
                )

            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                logger.error(
                    "github_invalid_response key_id=%s model=%s missing choices",
                    self.key_id,
                    request.model,
                )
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
                finish_reason=finish_reason,
                task_id=request.task_id,
            )

        except httpx.HTTPStatusError as e:
            latency = (time.monotonic() - t0) * 1000
            raw_body = e.response.text if e.response else ""
            safe_body = _sanitize_response(raw_body)
            logger.error(
                "github_http_error status=%s provider=%s model=%s",
                e.response.status_code,
                self.name,
                request.model,
            )

            # 429 — parse the exact wait time from the error body and
            # embed it so the orchestrator can set an accurate cooldown.
            if e.response.status_code == 429:
                m = re.search(r"wait (\d+) second", raw_body)
                wait_secs = int(m.group(1)) if m else 60
                raise RuntimeError(f"GitHub 429 rate limit wait={wait_secs}: {safe_body}") from e

            return LLMResponse.from_error(
                provider=f"{self.name}:{self.key_id}",
                model=request.model,
                error=f"HTTP {e.response.status_code}: {safe_body}",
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
