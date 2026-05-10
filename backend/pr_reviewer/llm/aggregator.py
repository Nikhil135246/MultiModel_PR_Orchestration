"""
Response aggregator — merges, ranks, and fuses multi-model responses.

Strategies:
  - merge        : concatenate with model attribution (default for PR reviews)
  - best_quality : pick the longest, most structured response
  - fastest      : pick the response with lowest latency
  - consensus    : find agreement patterns across responses
"""

from __future__ import annotations

import logging
import re
from typing import Literal

from .providers.base import LLMResponse

logger = logging.getLogger("llm.aggregator")

AggregationStrategy = Literal["merge", "best_quality", "fastest", "consensus"]


def aggregate_responses(
    responses: list[LLMResponse],
    strategy: AggregationStrategy = "merge",
) -> str:
    """
    Reduce a list of LLMResponses into a single output string.

    Only successful, non-empty responses are considered.
    Returns empty string if no usable responses.
    """
    usable = [r for r in responses if r.success and r.content.strip()]

    if not usable:
        logger.warning("aggregate: no usable responses out of %d total", len(responses))
        return ""

    if len(usable) == 1:
        return usable[0].content

    if strategy == "fastest":
        best = min(usable, key=lambda r: r.latency_ms)
        logger.info("aggregate_fastest model=%s latency=%.0fms", best.model, best.latency_ms)
        return best.content

    if strategy == "best_quality":
        best = _score_quality(usable)
        logger.info("aggregate_best_quality model=%s", best.model)
        return best.content

    if strategy == "consensus":
        return _consensus_merge(usable)

    # Default: merge with attribution
    return _attributed_merge(usable)


def _attributed_merge(responses: list[LLMResponse]) -> str:
    """Concatenate responses with clear model/provider attribution."""
    parts = ["# 🔍 Multi-Model PR Review\n"]
    parts.append(
        f"> *Generated from {len(responses)} models across "
        f"{len(set(r.provider for r in responses))} provider(s)*\n"
    )

    for i, resp in enumerate(responses, 1):
        parts.append("\n---\n")
        parts.append(
            f"### Model {i}: `{resp.model}` "
            f"({resp.provider}) — {resp.latency_ms:.0f}ms, "
            f"{resp.tokens_used} tokens\n"
        )
        parts.append(resp.content)

    return "\n".join(parts)


def _score_quality(responses: list[LLMResponse]) -> LLMResponse:
    """
    Heuristic quality scoring.

    Factors (all normalised 0-1, higher is better):
      - length        : longer is usually more thorough
      - structure      : count of markdown headings/bullets
      - completeness   : presence of expected sections
    """
    expected_sections = {"summary", "critical", "major", "minor", "verdict", "fix"}

    def score(r: LLMResponse) -> float:
        text = r.content.lower()
        # Length score (cap at 3000 chars)
        len_score = min(len(r.content) / 3000, 1.0)
        # Structure score
        headings = len(re.findall(r"^#{1,3}\s", r.content, re.MULTILINE))
        bullets = len(re.findall(r"^[-*]\s", r.content, re.MULTILINE))
        struct_score = min((headings + bullets) / 15, 1.0)
        # Completeness score
        found = sum(1 for s in expected_sections if s in text)
        completeness = found / len(expected_sections)

        return len_score * 0.3 + struct_score * 0.3 + completeness * 0.4

    return max(responses, key=score)


def _consensus_merge(responses: list[LLMResponse]) -> str:
    """
    Extract verdict consensus and merge unique issues.

    If ≥50% of models agree on a verdict, that verdict wins.
    All unique issues are kept regardless of model agreement.
    """
    verdicts: dict[str, int] = {}
    all_issues: list[str] = []

    verdict_pattern = re.compile(r"(APPROVE|REQUEST_CHANGES|COMMENT)", re.IGNORECASE)

    for resp in responses:
        # Extract verdict
        match = verdict_pattern.search(resp.content)
        if match:
            v = match.group(1).upper()
            verdicts[v] = verdicts.get(v, 0) + 1

        # Extract bullet points as individual issues
        issues = re.findall(r"^[-*]\s+(.+)$", resp.content, re.MULTILINE)
        all_issues.extend(issues)

    # Determine consensus verdict
    if verdicts:
        consensus_verdict = max(verdicts, key=verdicts.get)
        agreement = verdicts[consensus_verdict] / len(responses) * 100
        if agreement < 50:
            consensus_verdict = "COMMENT"
            agreement = 0
    else:
        consensus_verdict = "COMMENT"
        agreement = 0

    # Deduplicate issues (simple exact-match dedup)
    unique_issues = list(dict.fromkeys(all_issues))

    parts = [
        "# 🔍 Multi-Model Consensus Review\n",
        f"> *Consensus from {len(responses)} models — "
        f"Verdict: **{consensus_verdict}** ({agreement:.0f}% agreement)*\n",
    ]

    if unique_issues:
        parts.append("## All Issues Found\n")
        for issue in unique_issues:
            parts.append(f"- {issue}")

    parts.append(f"\n## Final Verdict\n{consensus_verdict}")

    return "\n".join(parts)
