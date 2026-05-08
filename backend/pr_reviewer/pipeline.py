from typing import Dict
from langsmith import traceable

from . import github as gh
from . import llm
from . import config


@traceable(name="pr_review", run_type="chain")
def run_pr_review(
    repo_full_name: str,
    pr_number: int,
    pr_title: str,
    pr_description: str,
) -> Dict:
    """Run the PR review pipeline and return a structured result."""
    print(f"\n{'='*60}")
    print(f"[PR DETECTED] {repo_full_name}#{pr_number}")
    print(f"[TITLE] {pr_title}")
    print(f"{'='*60}\n")

    metadata = gh.get_pr_metadata(repo_full_name, pr_number)
    print(
        f"[METADATA] Files: {metadata.get('files_changed', 0)}, +{metadata.get('additions', 0)}/-{metadata.get('deletions', 0)}"
    )

    diff = gh.fetch_pr_diff(repo_full_name, pr_number)
    if not diff:
        print("❌ Could not fetch diff. Aborting review.")
        return {"status": "error", "reason": "Could not fetch diff"}

    review = llm.review_with_gpt(diff, pr_title, pr_description, repo_full_name)
    if not review:
        print("❌ Could not generate review from GPT.")
        return {"status": "error", "reason": "GPT error"}

    print("[REVIEW GENERATED]\n")
    print(review)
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
