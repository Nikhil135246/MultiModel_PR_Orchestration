"""
Circuit breaker with DEGRADED state and rolling health window.

States
------
CLOSED    — normal operation, all requests pass through.
DEGRADED  — error_rate > degraded_threshold (default 20%).
             Requests still allowed but provider is deprioritized.
OPEN      — error_rate > open_threshold (default 50%) or
             consecutive_failures >= failure_threshold.
             Requests are blocked; provider is excluded from routing.
HALF_OPEN — recovery probe after open_timeout expires.

Health scoring
--------------
  healthy=1.0  degraded=0.5  open/half_open=0.0

The score is used by the orchestrator to sort providers before dispatch.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from enum import Enum
from typing import Awaitable, Callable, Optional, TypeVar

logger = logging.getLogger("llm.retry")

T = TypeVar("T")


class CircuitState(Enum):
    CLOSED    = "closed"
    DEGRADED  = "degraded"
    OPEN      = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """
    Per-provider circuit breaker with rolling error-rate window.

    Parameters
    ----------
    failure_threshold   : consecutive failures before OPEN
    recovery_timeout    : seconds before OPEN -> HALF_OPEN probe
    degraded_threshold  : rolling error rate (0-1) to enter DEGRADED
    open_threshold      : rolling error rate (0-1) to enter OPEN
    window_size         : number of requests in the rolling window
    name                : human-readable label for logging
    """

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout: float = 300.0,   # 5 min
        degraded_threshold: float = 0.20,  # 20 %
        open_threshold: float = 0.50,      # 50 %
        window_size: int = 100,
        name: str = "",
    ):
        self.failure_threshold   = failure_threshold
        self.recovery_timeout    = recovery_timeout
        self.degraded_threshold  = degraded_threshold
        self.open_threshold      = open_threshold
        self.window_size         = window_size
        self.name                = name

        self._state                  = CircuitState.CLOSED
        self._consecutive_failures   = 0
        self._opened_at: float       = 0.0
        self._total_successes: int   = 0
        self._total_failures: int    = 0
        self._half_open_probe_in_flight = False

        # Rolling window: True = success, False = failure
        self._window: deque[bool] = deque(maxlen=window_size)

    # ── State machine ────────────────────────────────────────────

    @property
    def state(self) -> CircuitState:
        """Return current state, auto-transitioning OPEN->HALF_OPEN."""
        if self._state == CircuitState.OPEN:
            if time.monotonic() - self._opened_at >= self.recovery_timeout:
                self._state = CircuitState.HALF_OPEN
                logger.info("circuit_half_open provider=%s", self.name)
        return self._state

    def allow_request(self) -> bool:
        s = self.state
        if s in (CircuitState.CLOSED, CircuitState.DEGRADED):
            return True
        if s == CircuitState.HALF_OPEN and not self._half_open_probe_in_flight:
            self._half_open_probe_in_flight = True
            return True
        return False

    def record_success(self) -> None:
        self._half_open_probe_in_flight = False
        self._consecutive_failures = 0
        self._total_successes += 1
        self._window.append(True)
        if self._state == CircuitState.HALF_OPEN:
            self._state = CircuitState.CLOSED
            logger.info("circuit_closed provider=%s (recovered)", self.name)
        else:
            self._update_state_from_window()

    def record_failure(self) -> None:
        if self._state == CircuitState.HALF_OPEN:
            self._half_open_probe_in_flight = False
            self._consecutive_failures += 1
            self._total_failures += 1
            self._window.append(False)
            self._trip_open()
            return
        self._consecutive_failures += 1
        self._total_failures += 1
        self._window.append(False)
        self._update_state_from_window()
        if self._consecutive_failures >= self.failure_threshold:
            self._trip_open()

    def _update_state_from_window(self) -> None:
        if len(self._window) < 10:
            return  # not enough data yet
        rate = self._error_rate()
        if rate >= self.open_threshold and self._state != CircuitState.OPEN:
            self._trip_open()
        elif rate >= self.degraded_threshold and self._state == CircuitState.CLOSED:
            self._state = CircuitState.DEGRADED
            logger.warning(
                "circuit_degraded provider=%s error_rate=%.0f%%",
                self.name, rate * 100,
            )
        elif rate < self.degraded_threshold and self._state == CircuitState.DEGRADED:
            self._state = CircuitState.CLOSED
            logger.info("circuit_recovered_from_degraded provider=%s", self.name)

    def _trip_open(self) -> None:
        if self._state != CircuitState.OPEN:
            self._state = CircuitState.OPEN
            self._opened_at = time.monotonic()
            logger.warning(
                "circuit_open provider=%s failures=%d error_rate=%.0f%%",
                self.name, self._consecutive_failures, self._error_rate() * 100,
            )

    def _error_rate(self) -> float:
        if not self._window:
            return 0.0
        return sum(1 for r in self._window if not r) / len(self._window)

    # ── Health scoring ───────────────────────────────────────────

    @property
    def health_score(self) -> float:
        """0.0 (open) → 0.5 (degraded) → 1.0 (healthy)."""
        s = self.state
        if s == CircuitState.CLOSED:
            return 1.0
        if s == CircuitState.DEGRADED:
            return 0.5
        return 0.0  # OPEN / HALF_OPEN

    @property
    def health_state(self) -> str:
        """Return explicit state string for availability checks."""
        return self.state.value

    @property
    def stats(self) -> dict:
        return {
            "state": self.state.value,
            "health_score": self.health_score,
            "consecutive_failures": self._consecutive_failures,
            "error_rate_pct": round(self._error_rate() * 100, 1),
            "window_size": len(self._window),
            "total_successes": self._total_successes,
            "total_failures": self._total_failures,
        }


class CircuitOpenError(Exception):
    """Raised when a request is rejected because the circuit is OPEN."""
    pass


# ── Retry wrapper ────────────────────────────────────────────────

async def with_retry(
    coro_factory: Callable[[], Awaitable[T]],
    max_retries: int = 3,
    base_delay: float = 2.0,
    max_delay: float = 60.0,
    circuit: Optional[CircuitBreaker] = None,
    label: str = "",
) -> T:
    """
    Retry an async callable with exponential backoff.

    Backoff: 2s, 4s, 8s … capped at 60s.
    Circuit breaker gates each attempt — OPEN raises CircuitOpenError
    immediately without waiting.

    On timeout (TimeoutError from watchdog): does NOT retry the same
    model — times out are treated as permanent for this request.
    """
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        if circuit and not circuit.allow_request():
            raise CircuitOpenError(
                f"Circuit breaker OPEN for {circuit.name}"
            )
        try:
            result = await coro_factory()
            if circuit:
                circuit.record_success()
            return result

        except TimeoutError as exc:
            # Watchdog timeout — don't retry (model is slow, not broken)
            logger.error(
                "retry_timeout_no_retry label=%s attempt=%d/%d",
                label, attempt + 1, max_retries + 1,
            )
            if circuit:
                circuit.record_failure()
            raise  # propagate immediately

        except Exception as exc:
            last_exc = exc
            if circuit:
                circuit.record_failure()

            if attempt == max_retries:
                logger.error(
                    "retry_exhausted label=%s attempts=%d error=%s",
                    label, attempt + 1, exc,
                )
                raise

            delay = min(base_delay * (2 ** attempt), max_delay)
            logger.warning(
                "retry attempt=%d/%d delay=%.1fs label=%s error=%s",
                attempt + 1, max_retries + 1, delay, label, exc,
            )
            await asyncio.sleep(delay)

    raise last_exc  # type: ignore[misc]
