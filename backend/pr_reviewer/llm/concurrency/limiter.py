"""
Rate limiting, concurrency control, and per-provider cooldown.

Classes
-------
RateLimiter      — sliding-window token bucket for RPM throttling.
ConcurrencyLimiter — asyncio.Semaphore wrapper.
CooldownTracker  — marks a provider in cooldown after a 429 and blocks
                   new requests until the cooldown window expires.
ProviderLimiter  — combines all three into one async context manager.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque

logger = logging.getLogger("llm.concurrency")


class RateLimiter:
    """
    Sliding-window rate limiter (requests per *window_seconds*).

    Blocks callers via asyncio.sleep until a slot is available.
    Thread-safe within a single event loop via asyncio.Lock.
    """

    def __init__(self, max_calls: int, window_seconds: float = 60.0):
        self.max_calls = max_calls
        self.window = window_seconds
        self._timestamps: deque[float] = deque()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                while self._timestamps and now - self._timestamps[0] > self.window:
                    self._timestamps.popleft()

                if len(self._timestamps) < self.max_calls:
                    self._timestamps.append(time.monotonic())
                    return

                sleep_for = self.window - (now - self._timestamps[0]) + 0.1

            logger.warning(
                "rate_limit_wait seconds=%.1f rpm_cap=%d",
                sleep_for, self.max_calls,
            )
            await asyncio.sleep(sleep_for)

    @property
    def current_usage(self) -> int:
        now = time.monotonic()
        return sum(1 for t in self._timestamps if now - t <= self.window)


class ConcurrencyLimiter:
    """Thin asyncio.Semaphore wrapper — caps max in-flight requests."""

    def __init__(self, max_concurrent: int):
        self._sem = asyncio.Semaphore(max_concurrent)
        self.max_concurrent = max_concurrent

    async def __aenter__(self):
        await self._sem.acquire()
        return self

    async def __aexit__(self, *exc):
        self._sem.release()


class CooldownTracker:
    """
    Per-provider cooldown registry.

    When a provider returns 429 UserByModel, the orchestrator calls
    set_cooldown(provider_key) to block that provider for N seconds.
    is_cooling() is checked before every request.

    Default cooldown: 120s (configurable per provider).
    """

    def __init__(self, default_cooldown: float = 120.0):
        self.default_cooldown = default_cooldown
        # provider_key -> monotonic timestamp when cooldown ends
        self._resume_at: dict[str, float] = {}

    def set_cooldown(self, provider_key: str, seconds: float | None = None) -> None:
        duration = seconds if seconds is not None else self.default_cooldown
        self._resume_at[provider_key] = time.monotonic() + duration
        logger.warning(
            "provider_cooldown_set key=%s duration=%.0fs",
            provider_key, duration,
        )

    def is_cooling(self, provider_key: str) -> bool:
        resume = self._resume_at.get(provider_key, 0.0)
        return time.monotonic() < resume

    def remaining(self, provider_key: str) -> float:
        resume = self._resume_at.get(provider_key, 0.0)
        return max(0.0, resume - time.monotonic())

    def clear(self, provider_key: str) -> None:
        self._resume_at.pop(provider_key, None)

    def all_cooling(self) -> dict[str, float]:
        now = time.monotonic()
        return {
            k: max(0.0, v - now)
            for k, v in self._resume_at.items()
            if now < v
        }


# Module-level singleton — shared by all ProviderLimiter instances
cooldown_tracker = CooldownTracker(default_cooldown=120.0)


class ProviderLimiter:
    """
    Combined limiter: RPM rate limit + concurrency semaphore.

    Usage:
        async with provider_limiter:
            response = await provider.complete(request)
    """

    def __init__(
        self,
        max_concurrent: int = 1,
        rpm: int | None = None,
    ):
        self._concurrency = ConcurrencyLimiter(max_concurrent)
        self._rate = RateLimiter(rpm) if rpm else None

    async def __aenter__(self):
        # RPM gate first (may sleep), then concurrency gate
        if self._rate:
            await self._rate.acquire()
        await self._concurrency.__aenter__()
        return self

    async def __aexit__(self, *exc):
        await self._concurrency.__aexit__(*exc)
