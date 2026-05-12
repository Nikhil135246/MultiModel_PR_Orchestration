"""
PR review pipeline — async orchestration of fetch → review → post.

This module is the bridge between the webhook handler and the LLM
orchestration layer.  All heavy work is async.
"""

from typing import Dict
from langsmith import traceable

from . import github as gh
from .llm import review_with_llm, get_health
from . import config


@traceable(name="pr_review", run_type="chain")
async def run_pr_review(
    repo_full_name: str,
    pr_number: int,
    pr_title: str,
    pr_description: str,
) -> Dict:
    """Run the async multi-model PR review pipeline and return a structured result."""
    print(f"\n{'='*60}")
    print(f"[PR DETECTED] {repo_full_name}#{pr_number}")
    print(f"[TITLE] {pr_title}")
    print(f"{'='*60}\n")

    metadata = gh.get_pr_metadata(repo_full_name, pr_number)
    print(
        f"[METADATA] Files: {metadata.get('files_changed', 0)}, "
        f"+{metadata.get('additions', 0)}/-{metadata.get('deletions', 0)}"
    )

    diff = gh.fetch_pr_diff(repo_full_name, pr_number)
    if not diff:
        print("❌ Could not fetch diff. Aborting review.")
        return {"status": "error", "reason": "Could not fetch diff"}

    # ── Async multi-model review ─────────────────────────────
    review = await review_with_llm(diff, pr_title, pr_description, repo_full_name)

    if not review:
        print("❌ Could not generate review from any model.")
        return {"status": "error", "reason": "All LLM providers failed"}

    print("[REVIEW GENERATED]\n")
    import hashlib
    review_hash = hashlib.sha256(review.encode()).hexdigest()[:12]
    review_len = len(review)
    redacted_preview = review[:200].replace("\n", "\\n") + ("..." if review_len > 200 else "")
    print(f"[Preview] Length: {review_len} chars | Hash: {review_hash}")
    print(f"[Preview] {redacted_preview}")
    print(f"\n{'='*60}\n")

    if config.POST_REVIEW_TO_GITHUB:
        posted = gh.post_pr_comment(repo_full_name, pr_number, review)
        if posted:
            print("✅ Review posted to PR conversation.")
        else:
            print("⚠️  Failed to post review to PR conversation.")

    return {
        "status": "success",
        "repo": repo_full_name,
        "pr": pr_number,
        "review_length": len(review),
        "review_preview": review[:200] + "...",
    }
