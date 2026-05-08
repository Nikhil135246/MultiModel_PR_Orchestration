import hmac
import hashlib
from typing import Optional
import requests
from langsmith import traceable

from . import config


def verify_github_signature(payload_body: bytes, signature_header: str) -> bool:
    """Verify webhook came from GitHub."""
    if not signature_header:
        return False

    hash_object = hmac.new(
        config.GITHUB_SECRET.encode(),
        msg=payload_body,
        digestmod=hashlib.sha256,
    )
    expected_sig = "sha256=" + hash_object.hexdigest()
    return hmac.compare_digest(expected_sig, signature_header)


@traceable(name="fetch_pr_diff", run_type="tool")
def fetch_pr_diff(repo_full_name: str, pr_number: int) -> Optional[str]:
    """Fetch the diff/patch for a PR from GitHub API."""
    print(f"[FETCHING DIFF] {repo_full_name}#{pr_number}")

    url = f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}"
    headers = {
        "Authorization": f"token {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3.diff",
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        return response.text
    except requests.RequestException as e:
        print(f"❌ Error fetching PR diff: {e}")
        return None


@traceable(name="get_pr_metadata", run_type="tool")
def get_pr_metadata(repo_full_name: str, pr_number: int) -> dict:
    """Fetch PR title, description, files changed."""
    url = f"https://api.github.com/repos/{repo_full_name}/pulls/{pr_number}"
    headers = {
        "Authorization": f"token {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }

    try:
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
        return {
            "title": data.get("title", ""),
            "description": data.get("body", ""),
            "author": data.get("user", {}).get("login", ""),
            "files_changed": data.get("changed_files", 0),
            "additions": data.get("additions", 0),
            "deletions": data.get("deletions", 0),
        }
    except requests.RequestException as e:
        print(f"❌ Error fetching PR metadata: {e}")
        return {}


@traceable(name="post_pr_comment", run_type="tool")
def post_pr_comment(repo_full_name: str, pr_number: int, review_text: str) -> bool:
    """Post a review comment to the PR conversation (issue comment)."""
    url = f"https://api.github.com/repos/{repo_full_name}/issues/{pr_number}/comments"
    headers = {
        "Authorization": f"token {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    payload = {"body": review_text}
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        response.raise_for_status()
        return True
    except requests.RequestException as e:
        print(f"❌ Error posting PR comment: {e}")
        return False
