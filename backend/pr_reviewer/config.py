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

GITHUB_MODELS: List[str] = _parse_models("GITHUB_MODELS", "gpt-4o,gpt-4o-mini")
NVIDIA_MODELS: List[str] = _parse_models("NVIDIA_MODELS", "meta/llama-3.1-70b-instruct")

# ── Concurrency Knobs ───────────────────────────────────────────

NVIDIA_RPM_LIMIT: int = int(os.getenv("NVIDIA_RPM_LIMIT", "40"))
MAX_CONCURRENT_GITHUB: int = int(os.getenv("MAX_CONCURRENT_GITHUB", "20"))
MAX_CONCURRENT_NVIDIA: int = int(os.getenv("MAX_CONCURRENT_NVIDIA", "10"))

# ── Retry / Circuit Breaker ─────────────────────────────────────

LLM_MAX_RETRIES: int = int(os.getenv("LLM_MAX_RETRIES", "3"))
LLM_REQUEST_TIMEOUT: float = float(os.getenv("LLM_REQUEST_TIMEOUT", "60"))
CIRCUIT_FAILURE_THRESHOLD: int = int(os.getenv("CIRCUIT_FAILURE_THRESHOLD", "5"))
CIRCUIT_RECOVERY_TIMEOUT: float = float(os.getenv("CIRCUIT_RECOVERY_TIMEOUT", "60"))

# ── LangSmith Observability ─────────────────────────────────────

LANGSMITH_TRACING = os.getenv("LANGSMITH_TRACING", "false").lower() in {"1", "true", "yes"}
LANGSMITH_PROJECT = os.getenv("LANGSMITH_PROJECT", "Multi model ai pr")

if not GITHUB_TOKEN and not GITHUB_TOKEN_1:
    print("⚠️  No GitHub tokens set. GitHub API & Models API calls will fail.")

# Configure LiteLLM to use LangSmith if requested (kept for backward compat)
if LANGSMITH_TRACING:
    litellm.callbacks = ["langsmith"]
    litellm.project = LANGSMITH_PROJECT
    litellm.num_retries = LLM_MAX_RETRIES
    litellm.request_timeout = int(LLM_REQUEST_TIMEOUT)
