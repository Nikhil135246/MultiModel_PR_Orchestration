"""
In-memory response cache with TTL.

Caches exact prompt+model combinations to avoid redundant API calls.
Uses a simple hash of the messages list as cache key.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
import threading
from collections import OrderedDict
from typing import Optional

from ..providers.base import LLMResponse

logger = logging.getLogger("llm.cache")


class ResponseCache:
    """
    Thread-safe in-memory FIFO cache with TTL expiration.

    Keys are hashed from (model, messages).  Only successful responses
    are cached.  Eviction is O(1): the oldest-inserted entry is removed
    when the cache reaches capacity.
    """

    def __init__(self, max_size: int = 256, ttl_seconds: float = 600.0):
        if not isinstance(max_size, int) or max_size <= 0:
            raise ValueError(f"max_size must be a positive integer, got {max_size}")
        if not isinstance(ttl_seconds, (int, float)) or ttl_seconds <= 0:
            raise ValueError(f"ttl_seconds must be a positive number, got {ttl_seconds}")
        self.max_size = max_size
        self.ttl = ttl_seconds
        self._store: OrderedDict[str, tuple[float, LLMResponse]] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def _make_key(provider_key: str, model: str, messages: list[dict]) -> str:
        raw = json.dumps({"provider": provider_key, "model": model, "messages": messages}, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()[:24]

    def get(self, provider_key: str, model: str, messages: list[dict]) -> Optional[LLMResponse]:
        key = self._make_key(provider_key, model, messages)
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            ts, resp = entry
            if time.monotonic() - ts > self.ttl:
                del self._store[key]
                return None
            logger.debug("cache_hit key=%s model=%s", key, model)
            return resp

    def put(self, provider_key: str, model: str, messages: list[dict], response: LLMResponse) -> None:
        if not response.success:
            return  # don't cache errors
        key = self._make_key(provider_key, model, messages)
        with self._lock:
            # O(1) FIFO eviction — drop the oldest-inserted entry
            if len(self._store) >= self.max_size:
                self._store.popitem(last=False)
            self._store[key] = (time.monotonic(), response)
            logger.debug("cache_put key=%s model=%s", key, model)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()

    @property
    def size(self) -> int:
        return len(self._store)
