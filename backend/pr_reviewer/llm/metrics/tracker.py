"""
Metrics tracker — records per-call and aggregate statistics.

Keeps everything in-memory (no external dependency).  Exposes a
.summary() dict suitable for JSON serialization or logging.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field

from ..providers.base import LLMResponse

logger = logging.getLogger("llm.metrics")


@dataclass
class _ProviderStats:
    total_calls: int = 0
    success_calls: int = 0
    failed_calls: int = 0
    total_tokens: int = 0
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_latency_ms: float = 0.0
    total_cost_usd: float = 0.0


class MetricsTracker:
    """Thread-safe in-memory metrics collector."""

    def __init__(self):
        self._stats: dict[str, _ProviderStats] = defaultdict(_ProviderStats)
        self._lock = threading.Lock()
        self._started_at = time.monotonic()

    def record(self, response: LLMResponse) -> None:
        """Record a single LLM response."""
        with self._lock:
            s = self._stats[response.provider]
            s.total_calls += 1
            if response.success:
                s.success_calls += 1
                s.total_tokens += response.tokens_used
                s.total_prompt_tokens += response.prompt_tokens
                s.total_completion_tokens += response.completion_tokens
                s.total_latency_ms += response.latency_ms
                s.total_cost_usd += response.cost_usd
            else:
                s.failed_calls += 1

    def summary(self) -> dict:
        """Return a serialisable summary of all provider stats."""
        with self._lock:
            uptime = time.monotonic() - self._started_at
            out = {"uptime_seconds": round(uptime, 1), "providers": {}}
            for prov, s in self._stats.items():
                avg_latency = (
                    round(s.total_latency_ms / s.success_calls, 1)
                    if s.success_calls
                    else 0.0
                )
                out["providers"][prov] = {
                    "total_calls": s.total_calls,
                    "success": s.success_calls,
                    "failed": s.failed_calls,
                    "success_rate": (
                        round(s.success_calls / s.total_calls * 100, 1)
                        if s.total_calls
                        else 0.0
                    ),
                    "total_tokens": s.total_tokens,
                    "avg_latency_ms": avg_latency,
                    "total_cost_usd": round(s.total_cost_usd, 6),
                }
            return out

    def reset(self) -> None:
        with self._lock:
            self._stats.clear()
            self._started_at = time.monotonic()
