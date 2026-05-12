"""
Task router — maps task types to execution strategies and model selections.

New in this revision
--------------------
- PR complexity analyser (analyzes title + description + diff size)
- Smart model tier routing: LIGHTWEIGHT vs SECURITY/LARGE
- FIRST_N execution strategy (return as soon as N successes arrive)
- Provider health-aware selection (skips OPEN/DEGRADED providers)
"""

from __future__ import annotations

import logging
import re
from enum import Enum
from typing import Callable, Optional

logger = logging.getLogger("llm.router")


# ── Execution strategies ─────────────────────────────────────────

class ExecutionStrategy(Enum):
    RACE     = "race"      # First success, cancel rest
    ALL      = "all"       # Wait for all, aggregate
    QUORUM   = "quorum"    # Wait for N successes, aggregate
    FALLBACK = "fallback"  # Sequential until one succeeds
    FIRST_N  = "first_n"  # Return as soon as N successes arrive, cancel rest


# ── Task types ───────────────────────────────────────────────────

class TaskType(Enum):
    PR_REVIEW       = "pr_review"
    PR_CHUNK_REVIEW = "pr_chunk_review"
    PR_SYNTHESIS    = "pr_synthesis"
    CODE_ANALYSIS   = "code_analysis"
    SUMMARIZATION   = "summarization"
    QUICK_QUERY     = "quick_query"


# ── PR complexity tiers ──────────────────────────────────────────

class PRComplexity(Enum):
    LIGHTWEIGHT = "lightweight"  # Small, non-sensitive changes
    SECURITY    = "security"     # Auth, crypto, permissions, SQL
    LARGE       = "large"        # Big diffs (> 8k chars)


# Keywords that flag a PR as security-sensitive
_SECURITY_KEYWORDS = frozenset({
    "auth", "jwt", "token", "password", "secret", "crypto", "hash",
    "sql", "injection", "xss", "csrf", "permission", "role", "admin",
    "privilege", "session", "cookie", "oauth", "key", "cert", "tls",
    "ssl", "cipher", "encrypt", "decrypt", "sign", "verify",
})

# Models suited to each tier
LIGHTWEIGHT_MODELS = frozenset({
    "gpt-4o-mini", "gpt-4.1-mini",
    "meta/llama-3.1-8b-instruct",
    "mistralai/mistral-7b-instruct",
    "qwen/qwen3-8b-instruct",
})

SECURITY_MODELS = frozenset({
    "gpt-4o", "gpt-4.1", "gpt-4.5", "gpt-5",
    "meta/llama-3.1-70b-instruct", "meta/llama-3.3-70b-instruct",
    "mistralai/mixtral-8x22b-instruct-v0.1",
    "moonshotai/kimi-k2.6",
    "qwen/qwen3-coder-480b-a35b-instruct",
    "deepseek-ai/deepseek-v3", "deepseek-ai/deepseek-v4-pro",
})


def analyze_pr_complexity(
    pr_title: str,
    pr_description: str,
    diff_size: int,
) -> PRComplexity:
    """
    Classify a PR's complexity tier based on content signals.

    Priority: SECURITY > LARGE > LIGHTWEIGHT
    """
    text = (pr_title + " " + (pr_description or "")).lower()
    words = set(re.findall(r"\b\w+\b", text))

    matched_stems = {stem for stem in _SECURITY_KEYWORDS if any(w.startswith(stem) for w in words)}
    if matched_stems:
        logger.info(
            "pr_complexity=security matched=%s",
            matched_stems,
        )
        return PRComplexity.SECURITY

    if diff_size > 8_000:
        logger.info("pr_complexity=large diff_size=%d", diff_size)
        return PRComplexity.LARGE

    return PRComplexity.LIGHTWEIGHT


# ── Strategy + quorum defaults ───────────────────────────────────

TASK_STRATEGY_MAP: dict[TaskType, ExecutionStrategy] = {
    TaskType.PR_REVIEW:       ExecutionStrategy.FIRST_N,   # return on 3 successes
    TaskType.PR_CHUNK_REVIEW: ExecutionStrategy.FIRST_N,
    TaskType.PR_SYNTHESIS:    ExecutionStrategy.FALLBACK,
    TaskType.CODE_ANALYSIS:   ExecutionStrategy.ALL,
    TaskType.SUMMARIZATION:   ExecutionStrategy.RACE,
    TaskType.QUICK_QUERY:     ExecutionStrategy.RACE,
}

FIRST_N_SIZE: dict[TaskType, int] = {
    TaskType.PR_REVIEW:       3,
    TaskType.PR_CHUNK_REVIEW: 2,
}

QUORUM_SIZE: dict[TaskType, int] = {
    TaskType.CODE_ANALYSIS: 2,
}


def get_strategy(task: TaskType) -> ExecutionStrategy:
    return TASK_STRATEGY_MAP.get(task, ExecutionStrategy.ALL)


def get_first_n(task: TaskType) -> int:
    return FIRST_N_SIZE.get(task, 3)


def get_quorum_size(task: TaskType) -> int:
    return QUORUM_SIZE.get(task, 2)


# ── Model selector ───────────────────────────────────────────────

class ModelSelector:
    """
    Selects (provider_key, model) pairs for a task.

    Respects:
      - Task type (chunk review vs full review vs synthesis)
      - PR complexity tier (lightweight vs security)
      - Provider health scores (skips OPEN providers)
    """

    def __init__(self):
        self._registry: dict[str, list[str]] = {}
        # provider_key -> health getter (returns float 0.0-1.0 or tuple(state, score))
        self._health_getters: dict[str, Callable[[], float | tuple[str, float]]] = {}

    def register(
        self,
        provider_key: str,
        models: list[str],
        health_getter: Callable[[], float | tuple[str, float]] | None = None,
    ) -> None:
        self._registry[provider_key] = models
        if health_getter:
            self._health_getters[provider_key] = health_getter
        logger.info(
            "model_selector_register provider=%s models=%s",
            provider_key, models,
        )

    def _is_available(self, provider_key: str) -> bool:
        getter = self._health_getters.get(provider_key)
        if getter is None:
            return True
        result = getter()
        if isinstance(result, tuple):
            state, _ = result
            return state != "open"  # HALF_OPEN is available for probing
        return result > 0.0  # 0.0 means OPEN — skip

    def _provider_score(self, provider_key: str) -> float:
        getter = self._health_getters.get(provider_key)
        return getter() if getter else 1.0

    def select(
        self,
        task: TaskType,
        complexity: PRComplexity = PRComplexity.LIGHTWEIGHT,
        max_models: Optional[int] = None,
    ) -> list[tuple[str, str]]:
        """
        Return (provider_key, model) pairs sorted by provider health score.

        For security PRs: prefer SECURITY_MODELS, include all available.
        For lightweight PRs: prefer LIGHTWEIGHT_MODELS first.
        Skips providers with health_score == 0 (OPEN circuit).
        """
        pairs: list[tuple[str, str]] = []

        # Sort providers by health score (healthy first)
        sorted_providers = sorted(
            self._registry.items(),
            key=lambda kv: self._provider_score(kv[0]),
            reverse=True,
        )

        for pkey, models in sorted_providers:
            if not self._is_available(pkey):
                logger.warning("model_selector skip_open provider=%s", pkey)
                continue

            if task == TaskType.PR_SYNTHESIS:
                # Single best model from first available provider
                if models:
                    pairs.append((pkey, models[0]))
                break

            if task in (TaskType.SUMMARIZATION, TaskType.QUICK_QUERY):
                # Fastest (first) model per provider
                if models:
                    pairs.append((pkey, models[0]))
                continue

            # PR_REVIEW / PR_CHUNK_REVIEW / CODE_ANALYSIS
            if complexity == PRComplexity.SECURITY:
                # Security: prefer heavyweight models, fall back to all
                heavy = [m for m in models if m in SECURITY_MODELS]
                chosen = heavy if heavy else models
            elif complexity == PRComplexity.LIGHTWEIGHT:
                # Lightweight: prefer fast models, fall back to all
                light = [m for m in models if m in LIGHTWEIGHT_MODELS]
                chosen = light if light else models[:1]
            else:
                # LARGE: use all models
                chosen = models

            for m in chosen:
                pairs.append((pkey, m))

        if max_models and len(pairs) > max_models:
            pairs = pairs[:max_models]

        logger.info(
            "model_select task=%s complexity=%s count=%d",
            task.value, complexity.value, len(pairs),
        )
        return pairs

    @property
    def total_providers(self) -> int:
        return len(self._registry)

    @property
    def total_models(self) -> int:
        return sum(len(m) for m in self._registry.values())
