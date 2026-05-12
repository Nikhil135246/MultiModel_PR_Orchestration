"""
Central orchestrator — the heart of the multi-provider LLM layer.

What changed in this revision
------------------------------
- Per-model watchdog timeouts (from concurrency.model_timeouts)
- Cooldown tracking: 429 responses trigger provider cooldown (120s)
- Circuit health gating: OPEN providers are skipped before any work
- FIRST_N execution strategy: return once N successes arrive, cancel rest
- Timeout errors do NOT retry (propagated immediately from retry.policy)
- All existing strategies (ALL, RACE, QUORUM, FALLBACK) unchanged
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional

from .providers.base import BaseProvider, LLMRequest, LLMResponse
from .providers.github_provider import GitHubProvider
from .providers.nvidia_nim_provider import NvidiaProvider
from .concurrency.limiter import ProviderLimiter, cooldown_tracker
from .concurrency.watchdog import with_watchdog
from .concurrency.model_timeouts import get_timeout
from .retry.policy import CircuitBreaker, CircuitOpenError, CircuitState, with_retry
from .cache.response_cache import ResponseCache
from .metrics.tracker import MetricsTracker
from .router import ExecutionStrategy

logger = logging.getLogger("llm.orchestrator")

# ── Global singletons ───────────────────────────────────────────

_providers: dict[str, BaseProvider] = {}
_limiters:  dict[str, ProviderLimiter] = {}
_circuits:  dict[str, CircuitBreaker] = {}
_cache   = ResponseCache(max_size=256, ttl_seconds=600)
_metrics = MetricsTracker()
_initialized = False


# ── Initialization ──────────────────────────────────────────────

def initialize(
    github_keys:             list[tuple[str, str]] | None = None,
    nvidia_keys:             list[tuple[str, str]] | None = None,
    github_models:           list[str] | None = None,
    nvidia_models:           list[str] | None = None,
    nvidia_rpm:              int   = 40,
    max_concurrent_github:   int   = 1,    # free-tier safe default
    max_concurrent_nvidia:   int   = 8,
    circuit_failure_threshold: int   = 5,
    circuit_recovery_timeout:  float = 300.0,  # 5 min
) -> None:
    global _providers, _limiters, _circuits, _initialized

    _providers.clear()
    _limiters.clear()
    _circuits.clear()
    _initialized = False

    gh_models = github_models or ["gpt-4o", "gpt-4o-mini"]
    nv_models = nvidia_models or ["meta/llama-3.1-70b-instruct"]

    for key_id, api_key in (github_keys or []):
        if not api_key:
            continue
        pkey = f"github:{key_id}"
        _providers[pkey] = GitHubProvider(api_key=api_key, key_id=key_id, models=gh_models)
        _limiters[pkey]  = ProviderLimiter(max_concurrent=max_concurrent_github)
        _circuits[pkey]  = CircuitBreaker(
            failure_threshold=circuit_failure_threshold,
            recovery_timeout=circuit_recovery_timeout,
            name=pkey,
        )
        logger.info("registered provider=%s models=%s concurrency=%d",
                    pkey, gh_models, max_concurrent_github)

    for key_id, api_key in (nvidia_keys or []):
        if not api_key:
            continue
        pkey = f"nvidia:{key_id}"
        _providers[pkey] = NvidiaProvider(api_key=api_key, key_id=key_id, models=nv_models)
        _limiters[pkey]  = ProviderLimiter(max_concurrent=max_concurrent_nvidia, rpm=nvidia_rpm)
        _circuits[pkey]  = CircuitBreaker(
            failure_threshold=circuit_failure_threshold,
            recovery_timeout=circuit_recovery_timeout,
            name=pkey,
        )
        logger.info("registered provider=%s models=%s rpm=%d concurrency=%d",
                    pkey, nv_models, nvidia_rpm, max_concurrent_nvidia)

    _initialized = True
    logger.info("orchestrator_ready providers=%d", len(_providers))


async def shutdown() -> None:
    global _providers, _limiters, _circuits, _initialized

    for pkey, provider in _providers.items():
        try:
            await provider.close()
        except Exception as e:
            logger.warning("close_error provider=%s error=%s", pkey, e)

    _providers.clear()
    _limiters.clear()
    _circuits.clear()
    _initialized = False


# ── Core: safe single-provider call ────────────────────────────

async def _call_safe(
    provider_key: str,
    request: LLMRequest,
    use_cache: bool = True,
    max_retries: int = 2,
) -> LLMResponse:
    """
    Full safety stack per call:
      cache check →
      cooldown gate →
      circuit gate →
      concurrency limiter →
      per-model watchdog timeout →
      retry with backoff →
      metrics + cache write
    """
    # ── Cache check ──────────────────────────────────────────
    # Run before the cooldown gate so a cached response is served
    # immediately even while the provider is in 429 backoff.
    if use_cache:
        cached = _cache.get(
            provider_key, request.model, request.messages,
            request.temperature, request.max_tokens,
        )
        if cached:
            logger.debug("cache_hit provider=%s model=%s", provider_key, request.model)
            _metrics.record(cached)
            return cached

    # ── Cooldown gate ─────────────────────────────────────────
    if cooldown_tracker.is_cooling(provider_key):
        remaining = cooldown_tracker.remaining(provider_key)
        return LLMResponse.from_error(
            provider=provider_key,
            model=request.model,
            error=f"Provider in cooldown for {remaining:.0f}s more (429 backoff)",
            task_id=request.task_id,
        )

    provider = _providers.get(provider_key)
    if not provider:
        return LLMResponse.from_error(
            provider=provider_key,
            model=request.model,
            error=f"Unknown provider: {provider_key}",
            task_id=request.task_id,
        )

    limiter = _limiters.get(provider_key)
    circuit = _circuits.get(provider_key)

    # Per-model timeout (replaces global 60s)
    model_timeout = get_timeout(request.model)

    async def _attempt() -> LLMResponse:
        async with limiter:
            return await with_watchdog(
                provider.complete(request),
                timeout=model_timeout,
                label=f"{provider_key}/{request.model}",
            )

    try:
        response = await with_retry(
            _attempt,
            max_retries=max_retries,
            circuit=circuit,
            label=f"{provider_key}/{request.model}",
        )
    except CircuitOpenError:
        response = LLMResponse.from_error(
            provider=provider_key,
            model=request.model,
            error="Circuit breaker OPEN — provider excluded",
            task_id=request.task_id,
        )
    except TimeoutError as e:
        # Watchdog fired — don't retry this model
        logger.error(
            "watchdog_timeout provider=%s model=%s timeout=%.1fs",
            provider_key, request.model, model_timeout,
        )
        response = LLMResponse.from_error(
            provider=provider_key,
            model=request.model,
            error=str(e),
            task_id=request.task_id,
        )
    except RuntimeError as e:
        err = str(e)
        if "429" in err:
            # Parse exact wait seconds from provider error, default 120s
            m = re.search(r"wait=(\d+)", err)
            cooldown_secs = int(m.group(1)) + 5 if m else 120
            cooldown_tracker.set_cooldown(provider_key, seconds=float(cooldown_secs))
            logger.warning(
                "cooldown_triggered provider=%s seconds=%s reason=429",
                provider_key, cooldown_secs,
            )
        response = LLMResponse.from_error(
            provider=provider_key,
            model=request.model,
            error=err,
            task_id=request.task_id,
        )
    except Exception as e:
        response = LLMResponse.from_error(
            provider=provider_key,
            model=request.model,
            error=f"Unexpected: {type(e).__name__}: {e}",
            task_id=request.task_id,
        )

    _metrics.record(response)
    if use_cache and response.success:
        _cache.put(
            provider_key, request.model, request.messages, response,
            request.temperature, request.max_tokens,
        )

    return response


# ── Parallel execution strategies ───────────────────────────────

async def run_parallel(
    calls: list[tuple[str, LLMRequest]],
    strategy: ExecutionStrategy = ExecutionStrategy.ALL,
    quorum_size: int = 2,
    first_n: int = 3,
    use_cache: bool = True,
) -> list[LLMResponse]:
    if not calls:
        return []

    if strategy == ExecutionStrategy.FALLBACK:
        return await _run_fallback(calls, use_cache)
    if strategy == ExecutionStrategy.RACE:
        return await _run_race(calls, use_cache)
    if strategy == ExecutionStrategy.QUORUM:
        return await _run_quorum(calls, quorum_size, use_cache)
    if strategy == ExecutionStrategy.FIRST_N:
        return await _run_first_n(calls, first_n, use_cache)

    return await _run_all(calls, use_cache)


async def _run_all(calls, use_cache):
    tasks = [
        asyncio.create_task(_call_safe(pkey, req, use_cache), name=f"{pkey}/{req.model}")
        for pkey, req in calls
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)
    responses: list[LLMResponse] = []
    for i, result in enumerate(results):
        if isinstance(result, LLMResponse):
            responses.append(result)
        elif isinstance(result, Exception):
            pkey, req = calls[i]
            responses.append(LLMResponse.from_error(
                provider=pkey, model=req.model,
                error=str(result), task_id=req.task_id,
            ))
    return responses


async def _run_race(calls, use_cache):
    tasks = [
        asyncio.create_task(_call_safe(pkey, req, use_cache), name=f"{pkey}/{req.model}")
        for pkey, req in calls
    ]
    winner: Optional[LLMResponse] = None
    last_failure: Optional[LLMResponse] = None
    while tasks:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        tasks = list(pending)
        for t in done:
            if t.exception():
                continue
            r = t.result()
            if isinstance(r, LLMResponse):
                if r.success:
                    winner = r
                    break
                else:
                    last_failure = r
        if winner:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            break
    if winner:
        return [winner]
    return [last_failure] if last_failure else []


async def _run_first_n(calls, n: int, use_cache):
    """
    Return as soon as *n* successful responses arrive.
    Cancel remaining tasks.  P50 latency = fastest n models.
    """
    tasks = [
        asyncio.create_task(_call_safe(pkey, req, use_cache), name=f"{pkey}/{req.model}")
        for pkey, req in calls
    ]
    successes: list[LLMResponse] = []

    while tasks and len(successes) < n:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        tasks = list(pending)
        for t in done:
            if t.exception():
                continue
            r = t.result()
            if isinstance(r, LLMResponse) and r.success:
                successes.append(r)
                if len(successes) >= n:
                    break

    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    # If we got fewer than n (some providers failed), return what we have
    return successes


async def _run_quorum(calls, quorum_size, use_cache):
    tasks = [
        asyncio.create_task(_call_safe(pkey, req, use_cache), name=f"{pkey}/{req.model}")
        for pkey, req in calls
    ]
    successes: list[LLMResponse] = []
    while tasks and len(successes) < quorum_size:
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        tasks = list(pending)
        for t in done:
            if t.exception():
                continue
            r = t.result()
            if isinstance(r, LLMResponse) and r.success:
                successes.append(r)
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    return successes


async def _run_fallback(calls, use_cache):
    for pkey, req in calls:
        resp = await _call_safe(pkey, req, use_cache)
        if resp.success:
            return [resp]
        logger.warning("fallback_skip provider=%s error=%s", pkey, resp.error)
    return []


# ── Accessors ───────────────────────────────────────────────────

def get_metrics() -> dict:
    return _metrics.summary()


def get_circuit_states() -> dict:
    return {k: cb.stats for k, cb in _circuits.items()}


def get_cooldown_states() -> dict:
    return cooldown_tracker.all_cooling()


def get_provider_keys() -> list[str]:
    return list(_providers.keys())


def get_provider_health() -> dict[str, float]:
    return {k: cb.health_score for k, cb in _circuits.items()}


def is_ready() -> bool:
    return _initialized and len(_providers) > 0
