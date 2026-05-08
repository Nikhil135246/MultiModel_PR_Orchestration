"""Application entrypoint: start the FastAPI app from pr_reviewer.webhook.

This file is intentionally thin after refactor: it prints startup info
and runs Uvicorn with the `app` exported from `pr_reviewer.webhook`.
"""

import uvicorn

from pr_reviewer.webhook import app
from pr_reviewer import config


if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("🚀 PR Code Reviewer MVP")
    print("=" * 60)
    print(f"GITHUB_TOKEN: {'✅ Set' if config.GITHUB_TOKEN else '❌ Not set'}")
    print(f"GITHUB_WEBHOOK_SECRET: {'✅ Set' if config.GITHUB_SECRET != 'dev-secret' else '⚠️  Using dev-secret'}")
    print("=" * 60)
    print("\nStarting FastAPI on http://0.0.0.0:8000")
    print("Webhook endpoint: POST /webhook")
    print("Health check: GET /health")
    print("=" * 60 + "\n")
    
    # start your backend app/server
    uvicorn.run(app, host="0.0.0.0", port=8000)