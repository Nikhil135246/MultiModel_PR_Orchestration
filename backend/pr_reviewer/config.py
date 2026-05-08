import os
import warnings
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

GITHUB_SECRET = os.getenv("GITHUB_WEBHOOK_SECRET", "dev-secret")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")
GITHUB_MODEL = os.getenv("GITHUB_MODEL", "gpt-4o-mini")
POST_REVIEW_TO_GITHUB = os.getenv("POST_REVIEW_TO_GITHUB", "false").lower() in {"1", "true", "yes"}

LANGSMITH_TRACING = os.getenv("LANGSMITH_TRACING", "false").lower() in {"1", "true", "yes"}
LANGSMITH_PROJECT = os.getenv("LANGSMITH_PROJECT", "Multi model ai pr")

if not GITHUB_TOKEN:
    print("⚠️  GITHUB_TOKEN not set. GitHub API & Models API calls will fail.")

# Configure LiteLLM to use LangSmith if requested
if LANGSMITH_TRACING:
    litellm.callbacks = ["langsmith"]
    litellm.project = LANGSMITH_PROJECT
    litellm.num_retries = int(os.getenv("LITELLM_NUM_RETRIES", "2"))
    litellm.request_timeout = int(os.getenv("LITELLM_TIMEOUT_SECONDS", "30"))
