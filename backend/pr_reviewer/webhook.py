"""
FastAPI webhook handler — receives GitHub PR events and triggers the
async review pipeline.

Startup/shutdown events initialise and tear down the LLM orchestrator.
"""

import asyncio
import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse

# Import custom GitHub helper functions
from . import github as gh

# Import PR review pipeline logic
from . import pipeline

# Import LLM orchestration layer
from . import llm as llm_layer

# Strong references to background review tasks (prevents GC mid-run)
ACTIVE_REVIEW_TASKS: set[asyncio.Task] = set()

_log = logging.getLogger("pr_reviewer.webhook")


# ── Lifespan: init / shutdown ───────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise LLM providers on startup, close them on shutdown."""
    llm_layer.setup_from_config()
    print(f"🚀 LLM orchestrator ready — {len(llm_layer.get_provider_keys())} provider(s)")
    yield

    # ── Drain in-flight review tasks ────────────────────────────
    if ACTIVE_REVIEW_TASKS:
        _log.info("shutdown: waiting for %d active review task(s)…", len(ACTIVE_REVIEW_TASKS))
        # Give tasks a short grace window to finish naturally
        _, still_pending = await asyncio.wait(
            list(ACTIVE_REVIEW_TASKS), timeout=30.0
        )
        if still_pending:
            _log.warning(
                "shutdown: cancelling %d task(s) that did not finish in time",
                len(still_pending),
            )
            for t in still_pending:
                t.cancel()
            # Await cancellations so finally-blocks and semaphore releases run
            await asyncio.gather(*still_pending, return_exceptions=True)

    await llm_layer.shutdown()
    print("🛑 LLM orchestrator shut down")



# Create FastAPI application instance
app = FastAPI(title="PR Code Reviewer", lifespan=lifespan)


# ── Webhook endpoint ────────────────────────────────────────────

@app.post("/webhook")
async def handle_webhook(request: Request):
    """Main webhook endpoint for GitHub PR events."""

    # Read raw request body sent by GitHub
    payload_body = await request.body()

    # Get GitHub webhook signature from headers
    signature = request.headers.get("X-Hub-Signature-256", "")

    # Verify request is actually from GitHub
    if not gh.verify_github_signature(payload_body, signature):
        print("❌ Invalid GitHub signature")
        raise HTTPException(status_code=401, detail="Invalid signature")

    # Convert JSON payload into Python dictionary
    try:
        payload = json.loads(payload_body)

    # Handle invalid JSON payload
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    # Get GitHub event action
    action = payload.get("action")

    # Ignore events other than PR opened or updated
    if action not in ["opened", "synchronize"]:
        print(f"[IGNORED] Action: {action}")
        return {"status": "ignored", "reason": f"action={action}"}

    # Get pull request data
    pr = payload.get("pull_request", {})

    # Ensure PR data exists
    if not pr:
        raise HTTPException(status_code=400, detail="No PR data in webhook")

    # Extract repository name
    repo_full_name = payload["repository"]["full_name"]

    # Extract PR number
    pr_number = pr["number"]

    # Extract PR title
    pr_title = pr["title"]

    # Extract PR description/body
    pr_description = pr.get("body", "")

    # Run automated PR review pipeline in background
    async def run_review_background():
        try:
            await pipeline.run_pr_review(
                repo_full_name,
                pr_number,
                pr_title,
                pr_description
            )
        except Exception as e:
            _log.error("Background review failed for PR #%s: %s", pr_number, e)

    task = asyncio.create_task(run_review_background())
    ACTIVE_REVIEW_TASKS.add(task)

    def _on_done(t: asyncio.Task) -> None:
        ACTIVE_REVIEW_TASKS.discard(t)
        if not t.cancelled() and t.exception() is not None:
            _log.error("review_task_error pr=%s error=%s", pr_number, t.exception())

    task.add_done_callback(_on_done)
    return JSONResponse(status_code=202, content={"status": "accepted", "message": "PR review queued"})



# ── Health + metrics endpoints ──────────────────────────────────

@app.get("/health")
def health():
    """Health check endpoint with LLM orchestrator status."""
    return {
        "status": "ok",
        "service": "PR Code Reviewer",
        "llm": llm_layer.get_health(),
    }


@app.get("/metrics")
def metrics():
    """Return LLM orchestrator metrics."""
    return llm_layer.get_metrics()