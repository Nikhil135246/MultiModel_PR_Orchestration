"""
llm/ — Multi-provider LLM orchestration layer.

Public API
----------
  review_with_llm()  — async PR review (drop-in replacement for old review_with_gpt)
  initialize()       — set up providers from config (call once at startup)
  shutdown()         — gracefully close HTTP clients
  get_metrics()      — return aggregated metrics dict
  get_health()       — provider health / circuit breaker states
"""

from __future__ import annotations

import logging
from typing import Optional

from .providers.base import LLMRequest, LLMResponse
from .orchestrator import (
    initialize,
    shutdown,
    run_parallel,
    get_metrics,
    get_circuit_states,
    get_cooldown_states,
    get_provider_keys,
    get_provider_health,
    is_ready,
)
from .router import (
    ExecutionStrategy,
    ModelSelector,
    TaskType,
    PRComplexity,
    analyze_pr_complexity,
    get_strategy,
    get_first_n,
)
from .chunker import chunk_diff
from .aggregator import aggregate_responses
from .prompts.templates import PromptBuilder

logger = logging.getLogger("llm")

# Module-level model selector — populated by setup_from_config()
_selector = ModelSelector()


def setup_from_config() -> None:
    """
    Read environment config and initialise the orchestrator + model selector.

    Imports config here to avoid circular imports — config.py loads .env,
    and this function wires everything together.
    """
    global _selector
    _selector = ModelSelector()

    from .. import config

    github_keys: list[tuple[str, str]] = []
    nvidia_keys: list[tuple[str, str]] = []

    # Collect GitHub keys
    if getattr(config, "GITHUB_TOKEN_1", None):
        github_keys.append(("gh_key_1", config.GITHUB_TOKEN_1))
    if getattr(config, "GITHUB_TOKEN_2", None):
        github_keys.append(("gh_key_2", config.GITHUB_TOKEN_2))
    # Backward compat: fall back to single GITHUB_TOKEN
    if not github_keys and getattr(config, "GITHUB_TOKEN", None):
        github_keys.append(("gh_key_1", config.GITHUB_TOKEN))

    # Collect NVIDIA keys
    if getattr(config, "NVIDIA_API_KEY_1", None):
        nvidia_keys.append(("nim_key_1", config.NVIDIA_API_KEY_1))
    if getattr(config, "NVIDIA_API_KEY_2", None):
        nvidia_keys.append(("nim_key_2", config.NVIDIA_API_KEY_2))

    gh_models = getattr(config, "GITHUB_MODELS", ["gpt-4o", "gpt-4o-mini"])
    nv_models = getattr(config, "NVIDIA_MODELS", ["meta/llama-3.1-70b-instruct"])
    nvidia_rpm = getattr(config, "NVIDIA_RPM_LIMIT", 40)
    max_gh = getattr(config, "MAX_CONCURRENT_GITHUB", 1)    # free-tier safe default
    max_nv = getattr(config, "MAX_CONCURRENT_NVIDIA", 8)
    circuit_thresh = getattr(config, "CIRCUIT_FAILURE_THRESHOLD", 5)
    circuit_timeout = getattr(config, "CIRCUIT_RECOVERY_TIMEOUT", 300.0)  # 5 min

    initialize(
        github_keys=github_keys,
        nvidia_keys=nvidia_keys,
        github_models=gh_models,
        nvidia_models=nv_models,
        nvidia_rpm=nvidia_rpm,
        max_concurrent_github=max_gh,
        max_concurrent_nvidia=max_nv,
        circuit_failure_threshold=circuit_thresh,
        circuit_recovery_timeout=circuit_timeout,
    )

    # Populate model selector from live registry
    for pkey in get_provider_keys():
        # provider_key format is "github:gh_key_1" or "nvidia:nim_key_1"
        prefix = pkey.split(":")[0]
        models = gh_models if prefix == "github" else nv_models
        _selector.register(pkey, models)

    logger.info(
        "llm_setup_complete providers=%d models=%d",
        _selector.total_providers,
        _selector.total_models,
    )


# ── Public high-level API ───────────────────────────────────────


async def review_with_llm(
    diff: str,
    pr_title: str,
    pr_description: str,
    repo_name: str,
) -> Optional[str]:
    """
    Async multi-model PR review.

    Now complexity-aware:
      - Analyses title + description for security keywords
      - Lightweight PRs go to fast models (FIRST_N=3)
      - Security PRs go to heavyweight models
      - Large diffs are chunked and synthesised
    """
    if not diff:
        return None

    complexity = analyze_pr_complexity(pr_title, pr_description, len(diff))
    chunks     = chunk_diff(diff, max_chars=12_000)
    strategy   = get_strategy(TaskType.PR_REVIEW)
    first_n    = get_first_n(TaskType.PR_REVIEW)

    if len(chunks) == 1:
        return await _review_single_chunk(
            chunks[0], pr_title, pr_description, repo_name,
            strategy, complexity, first_n,
        )
    else:
        return await _review_multi_chunk(
            chunks, pr_title, pr_description, repo_name, complexity
        )


async def _review_single_chunk(
    diff: str,
    pr_title: str,
    pr_description: str,
    repo_name: str,
    strategy: ExecutionStrategy,
    complexity: PRComplexity = PRComplexity.LIGHTWEIGHT,
    first_n: int = 3,
) -> Optional[str]:
    messages    = PromptBuilder.pr_review(diff, pr_title, pr_description, repo_name)
    model_pairs = _selector.select(TaskType.PR_REVIEW, complexity=complexity)

    if not model_pairs:
        logger.error("no models available for PR review")
        return None

    calls = [
        (pkey, LLMRequest(messages=messages, model=model, max_tokens=3000))
        for pkey, model in model_pairs
    ]

    responses  = await run_parallel(calls, strategy=strategy, first_n=first_n)
    successful = [r for r in responses if r.success]

    if not successful:
        logger.error("all providers failed for PR review")
        return None

    return aggregate_responses(successful, strategy="merge")


async def _review_multi_chunk(
    chunks: list[str],
    pr_title: str,
    pr_description: str,
    repo_name: str,
    complexity: PRComplexity = PRComplexity.LIGHTWEIGHT,
) -> Optional[str]:
    model_pairs = _selector.select(TaskType.PR_CHUNK_REVIEW, complexity=complexity)
    if not model_pairs:
        logger.error("no models available for chunk review")
        return None

    chunk_reviews: dict[int, list[str]] = {i: [] for i in range(len(chunks))}

    for ci, chunk in enumerate(chunks):
        messages = PromptBuilder.pr_chunk_review(
            chunk, pr_title, repo_name, ci, len(chunks)
        )
        calls = [
            (pkey, LLMRequest(messages=messages, model=model, max_tokens=2000))
            for pkey, model in model_pairs
        ]
        responses = await run_parallel(
            calls,
            strategy=ExecutionStrategy.FIRST_N,
            first_n=get_first_n(TaskType.PR_CHUNK_REVIEW),
        )
        for r in responses:
            if r.success and r.content.strip():
                chunk_reviews[ci].append(r.content)

    partial_reviews = []
    for ci in sorted(chunk_reviews.keys()):
        partial_reviews.extend(chunk_reviews[ci])

    if not partial_reviews:
        logger.error("all chunk reviews failed")
        return None

    synth_messages = PromptBuilder.pr_synthesis(
        partial_reviews, pr_title, pr_description, repo_name
    )
    synth_pairs = _selector.select(TaskType.PR_SYNTHESIS)

    if not synth_pairs:
        return "\n\n---\n\n".join(partial_reviews)

    synth_calls = [
        (pkey, LLMRequest(messages=synth_messages, model=model, max_tokens=3000))
        for pkey, model in synth_pairs
    ]
    synth_responses = await run_parallel(synth_calls, strategy=ExecutionStrategy.FALLBACK)
    if synth_responses and synth_responses[0].success:
        return synth_responses[0].content

    return "\n\n---\n\n".join(partial_reviews)


def get_health() -> dict:
    """Return full health status for the /health endpoint."""
    return {
        "ready":    is_ready(),
        "providers": get_provider_keys(),
        "circuits":  get_circuit_states(),
        "cooldowns": get_cooldown_states(),
        "health_scores": get_provider_health(),
        "metrics":   get_metrics(),
        "model_selector": {
            "total_providers": _selector.total_providers,
            "total_models":    _selector.total_models,
        },
    }
