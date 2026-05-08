from typing import Optional
from langsmith import traceable
import litellm

from . import config


@traceable(name="review_with_gpt", run_type="llm")
def review_with_gpt(
    diff: str,
    pr_title: str,
    pr_description: str,
    repo_name: str,
) -> Optional[str]:
    """Send diff to GPT and get structured review."""
    print("[SENDING TO GPT]")

    system_prompt = """You are an expert code reviewer. Analyze the provided PR diff and provide a structured review.

Format your response EXACTLY as follows:

# PR Review: {PR_TITLE}

## Summary
Brief summary of changes (2-3 sentences)

## Critical Issues
List critical bugs, security issues, or showstoppers (use "-" for bullets). If none, write "None."

## Major Issues
List significant issues that should be addressed (use "-" for bullets). If none, write "None."

## Minor Issues
List minor issues, style concerns, or suggestions (use "-" for bullets). If none, write "None."

## Suggested Fixes
Provide specific code suggestions or improvements (code blocks with ``` fences). If none, write "None."

## Final Verdict
APPROVE, REQUEST_CHANGES, or COMMENT (single line)"""

    user_prompt = f"""Repository: {repo_name}
PR Title: {pr_title}
PR Description: {pr_description}

---DIFF---
{diff[:8000]}  # Truncate to first 8k chars to avoid token limits

Please review this PR carefully and provide structured feedback."""

    try:
        response = litellm.completion(
            model=config.GITHUB_MODEL,
            api_key=config.GITHUB_TOKEN,
            api_base="https://models.inference.ai.azure.com",
            custom_llm_provider="github",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
            max_tokens=2000,
        )
        review_text = response["choices"][0]["message"]["content"]
        return review_text
    except Exception as e:
        print(f"❌ Error calling GitHub Models API via LiteLLM: {e}")
        response_text = getattr(getattr(e, "response", None), "text", None)
        if response_text:
            print(f"❌ GitHub Models response: {response_text}")
        return None
