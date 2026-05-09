"""
Prompt templates for different task types.

Each builder returns a list[dict] in OpenAI message format.
Templates are kept here to decouple prompt engineering from orchestration logic.
"""

from __future__ import annotations

PR_REVIEW_SYSTEM = """\
You are an expert code reviewer. Analyze the provided PR diff and provide a structured review.

Format your response EXACTLY as follows:

# PR Review: {pr_title}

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

PR_CHUNK_REVIEW_SYSTEM = """\
You are an expert code reviewer. You are reviewing a PARTIAL diff from a larger PR.
Focus only on the code changes shown.  Do NOT comment on missing context.

Format your response EXACTLY as follows:

## Issues Found
List any bugs, security issues, logic errors, or improvements (use "-" for bullets). If none, write "None."

## Suggested Fixes
Provide specific code suggestions (code blocks with ``` fences). If none, write "None."

## Severity
Rate overall severity: CRITICAL / MAJOR / MINOR / CLEAN"""

PR_SYNTHESIS_SYSTEM = """\
You are a senior engineering lead.  You have received multiple partial code reviews
from different reviewers for the same PR.  Your job is to:

1. Merge all findings into a single cohesive review
2. De-duplicate overlapping observations
3. Rank issues by severity
4. Produce one unified Final Verdict

Format your response EXACTLY as follows:

# PR Review: {pr_title}

## Summary
Brief summary of changes (2-3 sentences)

## Critical Issues
Merged list of critical issues from all reviewers. If none, write "None."

## Major Issues
Merged list of major issues. If none, write "None."

## Minor Issues
Merged list of minor issues. If none, write "None."

## Suggested Fixes
Best code suggestions from all reviewers (code blocks). If none, write "None."

## Final Verdict
APPROVE, REQUEST_CHANGES, or COMMENT (single line)"""

CODE_ANALYSIS_SYSTEM = """\
You are a senior software architect. Analyze the provided code and give a structured assessment.

Focus on: architecture, design patterns, maintainability, performance, security, and test coverage.

Provide actionable recommendations."""


class PromptBuilder:
    """Factory for structured message lists."""

    @staticmethod
    def pr_review(
        diff: str,
        pr_title: str,
        pr_description: str,
        repo_name: str,
    ) -> list[dict]:
        system = PR_REVIEW_SYSTEM.replace("{pr_title}", pr_title)
        user = (
            f"Repository: {repo_name}\n"
            f"PR Title: {pr_title}\n"
            f"PR Description: {pr_description}\n\n"
            f"---DIFF---\n{diff}\n\n"
            "Please review this PR carefully and provide structured feedback."
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    @staticmethod
    def pr_chunk_review(
        chunk: str,
        pr_title: str,
        repo_name: str,
        chunk_index: int,
        total_chunks: int,
    ) -> list[dict]:
        system = PR_CHUNK_REVIEW_SYSTEM
        user = (
            f"Repository: {repo_name}\n"
            f"PR Title: {pr_title}\n"
            f"Chunk {chunk_index + 1} of {total_chunks}\n\n"
            f"---DIFF CHUNK---\n{chunk}\n\n"
            "Review this chunk and report any issues found."
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    @staticmethod
    def pr_synthesis(
        partial_reviews: list[str],
        pr_title: str,
        pr_description: str,
        repo_name: str,
    ) -> list[dict]:
        system = PR_SYNTHESIS_SYSTEM.replace("{pr_title}", pr_title)
        reviews_block = "\n\n---\n\n".join(
            f"### Reviewer {i + 1}\n{r}" for i, r in enumerate(partial_reviews)
        )
        user = (
            f"Repository: {repo_name}\n"
            f"PR Title: {pr_title}\n"
            f"PR Description: {pr_description}\n\n"
            f"Below are {len(partial_reviews)} partial reviews from different "
            f"models/chunks. Merge them into one unified review.\n\n"
            f"{reviews_block}"
        )
        return [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]

    @staticmethod
    def code_analysis(code: str, file_path: str = "") -> list[dict]:
        user = f"File: {file_path}\n\n```\n{code}\n```\n\nAnalyze this code."
        return [
            {"role": "system", "content": CODE_ANALYSIS_SYSTEM},
            {"role": "user", "content": user},
        ]
