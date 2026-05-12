"""
Per-model timeout registry.

Models are classified into three tiers based on their known inference speed.
Any model not explicitly listed falls back to the MEDIUM default (60s).

Classification rules:
  SMALL  (<= 10B params, mini/lite variants)  -> 30s
  MEDIUM (mid-size, general purpose)           -> 60s
  LARGE  (70B+, reasoning, coding giants)      -> 120s
"""

from __future__ import annotations

# ── Per-model explicit overrides ─────────────────────────────────

MODEL_TIMEOUTS: dict[str, float] = {
    # GitHub / OpenAI
    "gpt-4o-mini":           30.0,
    "gpt-4o":                60.0,
    "gpt-4.1-mini":          30.0,
    "gpt-4.1":               60.0,
    "gpt-4.5":               60.0,
    "gpt-5":                 90.0,
    "o1-mini":               60.0,
    "o1":                   120.0,
    "o3-mini":               60.0,
    "o3":                   120.0,

    # NVIDIA NIM — Meta LLaMA
    "meta/llama-3.1-8b-instruct":   30.0,
    "meta/llama-3.1-70b-instruct":  90.0,
    "meta/llama-3.1-405b-instruct": 120.0,
    "meta/llama-3.3-70b-instruct":  90.0,

    # NVIDIA NIM — Mistral / Mixtral
    "mistralai/mistral-7b-instruct":    30.0,
    "mistralai/mixtral-8x7b-instruct":  60.0,
    "mistralai/mixtral-8x22b-instruct-v0.1": 90.0,

    # NVIDIA NIM — Qwen
    "qwen/qwen3-coder-480b-a35b-instruct": 120.0,
    "qwen/qwen3-235b-a22b-instruct":       120.0,
    "qwen/qwen3-30b-a3b-instruct":          60.0,
    "qwen/qwen3-8b-instruct":               30.0,

    # NVIDIA NIM — Moonshotai Kimi
    "moonshotai/kimi-k2.6":   90.0,

    # NVIDIA NIM — DeepSeek
    "deepseek-ai/deepseek-r1":          120.0,
    "deepseek-ai/deepseek-v3":          120.0,
    "deepseek-ai/deepseek-v4-pro":      120.0,
}

# Tier defaults
TIMEOUT_SMALL:  float = 30.0
TIMEOUT_MEDIUM: float = 60.0
TIMEOUT_LARGE:  float = 120.0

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
