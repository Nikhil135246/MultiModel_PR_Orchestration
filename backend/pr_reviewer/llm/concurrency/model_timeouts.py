"""
Per-model timeout registry.

Models are classified into three tiers based on their known inference speed.
Any model not explicitly listed falls back to the MEDIUM default.

Tier defaults are driven by env-configurable constants in config.py:
  SMALL  (<= 10B params, mini/lite variants)  -> LLM_TIMEOUT_LIGHTWEIGHT (default  60 s)
  MEDIUM (mid-size, general purpose)           -> LLM_TIMEOUT_MEDIUM      (default 120 s)
  LARGE  (70B+, reasoning, coding giants)      -> LLM_TIMEOUT_PREMIUM     (default 300 s)

IMPORTANT — raising LARGE/PREMIUM beyond 300 s requires:
  - Progress indicators so callers know the request is alive
  - Monitoring/alerting on p99 latency
  - Request queuing so one slow model doesn’t starve others
"""

from __future__ import annotations

from pr_reviewer.config import (
    LLM_TIMEOUT_LIGHTWEIGHT,
    LLM_TIMEOUT_MEDIUM,
    LLM_TIMEOUT_PREMIUM,
)

# ── Per-model explicit overrides ─────────────────────────────────

MODEL_TIMEOUTS: dict[str, float] = {
    # GitHub / OpenAI
    "gpt-4o-mini":           60.0,
    "gpt-4o":                120.0,
    "gpt-4.1-mini":          60.0,
    "gpt-4.1":               120.0,
    "gpt-4.5":               180.0,
    "gpt-5":                 300.0,
    "o1-mini":               120.0,
    "o1":                   300.0,
    "o3-mini":               180.0,
    # o3 is a long-running reasoning model; 300 s is the safe default.
    # Raise LLM_TIMEOUT_PREMIUM (env) only with monitoring + queuing in place.
    "o3":                   300.0,

    # NVIDIA NIM — Meta LLaMA
    "meta/llama-3.1-8b-instruct":   60.0,
    "meta/llama-3.1-70b-instruct":  180.0,
    "meta/llama-3.1-405b-instruct": 300.0,
    "meta/llama-3.3-70b-instruct":  180.0,

    # NVIDIA NIM — Mistral / Mixtral
    "mistralai/mistral-7b-instruct":    60.0,
    "mistralai/mixtral-8x7b-instruct":  120.0,
    "mistralai/mixtral-8x22b-instruct-v0.1": 180.0,

    # NVIDIA NIM — Qwen
    "qwen/qwen3-coder-480b-a35b-instruct": 300.0,
    "qwen/qwen3-235b-a22b-instruct":       300.0,
    "qwen/qwen3-30b-a3b-instruct":          120.0,
    "qwen/qwen3-8b-instruct":               60.0,

    # NVIDIA NIM — Moonshotai Kimi
    "moonshotai/kimi-k2.6":   180.0,

    # NVIDIA NIM — DeepSeek
    # deepseek-r1 is a reasoning model; 300 s matches PREMIUM default.
    # Raise via LLM_TIMEOUT_PREMIUM env var only with infra safeguards.
    "deepseek-ai/deepseek-r1":          300.0,
    "deepseek-ai/deepseek-v3":          300.0,
    "deepseek-ai/deepseek-v4-pro":      300.0,
}

# Tier defaults — sourced from config.py env-configurable constants.
# Override at runtime via LLM_TIMEOUT_LIGHTWEIGHT / LLM_TIMEOUT_MEDIUM /
# LLM_TIMEOUT_PREMIUM environment variables.
TIMEOUT_SMALL:  float = float(LLM_TIMEOUT_LIGHTWEIGHT)   # default  60 s
TIMEOUT_MEDIUM: float = float(LLM_TIMEOUT_MEDIUM)         # default 120 s
TIMEOUT_LARGE:  float = float(LLM_TIMEOUT_PREMIUM)        # default 300 s

# Keyword patterns for auto-classification of unknown models
_SMALL_KEYWORDS  = ("mini", "small", "lite", "8b", "7b", "3b", "1b")
_LARGE_KEYWORDS  = ("70b", "72b", "180b", "235b", "405b", "480b", "671b",
                    "r1", "v3", "v4", "k2", "o1", "o3", "-pro", "coder-")


def get_timeout(model: str) -> float:
    """
    Return the watchdog timeout in seconds for *model*.

    Lookup order:
      1. Exact match in MODEL_TIMEOUTS
      2. Keyword-based tier classification
      3. TIMEOUT_MEDIUM default
    """
    if model in MODEL_TIMEOUTS:
        return MODEL_TIMEOUTS[model]

    lower = model.lower()
    if any(kw in lower for kw in _LARGE_KEYWORDS):
        return TIMEOUT_LARGE
    if any(kw in lower for kw in _SMALL_KEYWORDS):
        return TIMEOUT_SMALL
    return TIMEOUT_MEDIUM
