"""
Centralised configuration — loads .env and exposes typed settings.

All new multi-provider settings are backward-compatible:
  - If GITHUB_TOKEN_1 is not set, falls back to GITHUB_TOKEN.
  - NVIDIA keys are optional — the orchestrator just skips them.
"""

import os
import warnings
from typing import List

import litellm
from dotenv import load_dotenv

# Load env
load_dotenv()

# Silence noisy Pydantic v2 serializer warnings from token details
warnings.filterwarnings(
    "ignore",
    message="Pydantic serializer warnings:.*CompletionTokensDetails.*PromptTokensDetails.*",
    category=UserWarning
)

# ── GitHub Config ────────────────────────────────────────────────

GITHUB_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "dev-secret")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_MODEL = os.getenv("GITHUB_MODEL", "gpt-4o-mini")
POST_REVIEW_TO_GITHUB = os.getenv("POST_REVIEW_TO_GITHUB", "false").lower() in {"1", "true", "yes"}

# ── Multi-Key GitHub Tokens ─────────────────────────────────────

GITHUB_TOKEN_1: str = os.getenv("GITHUB_TOKEN_1", "") or os.getenv("GITHUB_TOKEN", "")
GITHUB_TOKEN_2: str = os.getenv("GITHUB_TOKEN_2", "")

# ── NVIDIA NIM Keys ─────────────────────────────────────────────

NVIDIA_API_KEY_1: str = os.getenv("NVIDIA_API_KEY_1", "")
NVIDIA_API_KEY_2: str = os.getenv("NVIDIA_API_KEY_2", "")

# ── Model Rosters ───────────────────────────────────────────────

def _parse_models(env_key: str, defaults: str) -> List[str]:
    raw = os.getenv(env_key, defaults)
    return [m.strip() for m in raw.split(",") if m.strip()]


def _get_int(env_key: str, default: int) -> int:
    try:
        return int(os.getenv(env_key, str(default)))
    except (TypeError, ValueError):
        import logging
        logging.getLogger("pr_reviewer.config").warning(
            "Invalid value for %s, using default %d", env_key, default
        )
        return default


def _get_float(env_key: str, default: float) -> float:
    try:
        return float(os.getenv(env_key, str(default)))
    except (TypeError, ValueError):
        import logging
        logging.getLogger("pr_reviewer.config").warning(
            "Invalid value for %s, using default %f", env_key, default
        )
        return default


GITHUB_MODELS: List[str] = _parse_models("GITHUB_MODELS", "gpt-4o,gpt-4o-mini")
NVIDIA_MODELS: List[str] = _parse_models("NVIDIA_MODELS", "meta/llama-3.1-70b-instruct")

# ── Concurrency Knobs ────────────────────────────────────────────

NVIDIA_RPM_LIMIT: int = _get_int("NVIDIA_RPM_LIMIT", 40)
MAX_CONCURRENT_GITHUB: int = _get_int("MAX_CONCURRENT_GITHUB", 20)
MAX_CONCURRENT_NVIDIA: int = _get_int("MAX_CONCURRENT_NVIDIA", 10)

# ── Retry / Circuit Breaker ─────────────────────────────────────

LLM_MAX_RETRIES: int = _get_int("LLM_MAX_RETRIES", 3)
LLM_REQUEST_TIMEOUT: float = _get_float("LLM_REQUEST_TIMEOUT", 60.0)
CIRCUIT_FAILURE_THRESHOLD: int = _get_int("CIRCUIT_FAILURE_THRESHOLD", 5)
CIRCUIT_RECOVERY_TIMEOUT: float = _get_float("CIRCUIT_RECOVERY_TIMEOUT", 60.0)

# ── Tier-Based LLM Timeouts (seconds) ────────────────────────────
#
# Timeout hierarchy (highest precedence wins):
#   1. Per-model explicit entry in MODEL_TIMEOUTS (model_timeouts.py)
#   2. Keyword-inferred tier timeout below (LIGHTWEIGHT / MEDIUM / PREMIUM)
#   3. LLM_REQUEST_TIMEOUT — global fallback, also assigned to
#      litellm.request_timeout at module import time (see bottom of this file).
#
# In practice: tier-specific timeout > LLM_REQUEST_TIMEOUT.
# Set env vars to tune per-deployment without touching code.

LLM_TIMEOUT_LIGHTWEIGHT: int = _get_int("LLM_TIMEOUT_LIGHTWEIGHT", 60)
LLM_TIMEOUT_MEDIUM:      int = _get_int("LLM_TIMEOUT_MEDIUM",      120)
# Reasoning / large models: default 300 s — override with LLM_TIMEOUT_PREMIUM.
# 600 s risks long-blocking requests; raise only after adding progress
# monitoring, alerts, and request queuing in your infra.
LLM_TIMEOUT_PREMIUM:     int = _get_int("LLM_TIMEOUT_PREMIUM",     300)
LLM_TIMEOUT_SECURITY:    int = _get_int("LLM_TIMEOUT_SECURITY",    300)

# ── LangSmith Observability ─────────────────────────────────────

LANGSMITH_TRACING = os.getenv("LANGSMITH_TRACING", "false").lower() in {"1", "true", "yes"}
LANGSMITH_PROJECT = os.getenv("LANGSMITH_PROJECT", "Multi model ai pr")

if not GITHUB_TOKEN and not GITHUB_TOKEN_1:
    print("⚠️  No GitHub tokens set. GitHub API & Models API calls will fail.")

# Configure litellm retry/timeout settings unconditionally
litellm.num_retries = LLM_MAX_RETRIES
litellm.request_timeout = int(LLM_REQUEST_TIMEOUT)

# Configure LiteLLM to use LangSmith if requested (kept for backward compat)
if LANGSMITH_TRACING:
    litellm.callbacks = ["langsmith"]
    litellm.project = LANGSMITH_PROJECT
