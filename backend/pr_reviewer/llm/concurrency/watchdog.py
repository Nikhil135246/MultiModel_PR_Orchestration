"""
Watchdog — hard timeout wrapper for async coroutines.

Prevents hung requests from blocking the pipeline indefinitely.
Uses asyncio.wait_for which cancels the underlying task on timeout.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TypeVar

logger = logging.getLogger("llm.concurrency.watchdog")

T = TypeVar("T")


async def with_watchdog(
    coro,
    timeout: float,
    label: str = "",
) -> T:
    """
    Execute *coro* with a hard timeout.

    On timeout the coroutine is **cancelled** (not just abandoned),
    preventing resource leaks from stuck HTTP connections.

    Raises TimeoutError with a descriptive label.
    """
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except asyncio.TimeoutError:
        msg = f"Watchdog timeout after {timeout:.1f}s"
        if label:
            msg += f" [{label}]"
        logger.error(msg)
        raise TimeoutError(msg) from None
