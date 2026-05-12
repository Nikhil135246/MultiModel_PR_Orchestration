"""
Diff chunker — intelligently splits large diffs for parallel processing.

Splitting strategy:
  1. Try to split on ``diff --git`` file boundaries (cleanest).
  2. If a single file diff exceeds max_chars, split on hunk headers (``@@``).
  3. Final fallback: hard character split with overlap.
"""

from __future__ import annotations

import logging
import re
from typing import Generator

logger = logging.getLogger("llm.chunker")

# Regex for diff file boundaries
_FILE_BOUNDARY = re.compile(r"^diff --git ", re.MULTILINE)
# Regex for hunk headers
_HUNK_HEADER = re.compile(r"^@@\s", re.MULTILINE)


def chunk_diff(
    diff: str,
    max_chars: int = 12_000,
    overlap: int = 300,
) -> list[str]:
    """
    Split a unified diff into chunks, each ≤ max_chars.

    Returns a list of 1+ chunks.  Small diffs pass through as a single
    chunk, so single-chunk PRs incur no overhead.
    """
    if not diff:
        return []

    if len(diff) <= max_chars:
        return [diff]

    # ── Phase 1: split on file boundaries ────────────────────────
    file_sections = _split_on_pattern(_FILE_BOUNDARY, diff, prefix="diff --git ")
    chunks = _pack_sections(file_sections, max_chars)

    # ── Phase 2: break oversized file chunks on hunks ────────────
    final: list[str] = []
    for chunk in chunks:
        if len(chunk) <= max_chars:
            final.append(chunk)
        else:
            hunk_sections = _split_on_pattern(_HUNK_HEADER, chunk, prefix="@@ ")
            sub_chunks = _pack_sections(hunk_sections, max_chars)
            for sc in sub_chunks:
                if len(sc) <= max_chars:
                    final.append(sc)
                else:
                    # Phase 3: hard split with overlap
                    final.extend(_hard_split(sc, max_chars, overlap))

    logger.info("chunked diff: %d chars → %d chunks", len(diff), len(final))
    return final


def _split_on_pattern(
    pattern: re.Pattern, text: str, prefix: str = ""
) -> list[str]:
    """Split text on a regex pattern, preserving the matched prefix in each section."""
    positions = [m.start() for m in pattern.finditer(text)]
    if not positions:
        return [text]

    sections: list[str] = []
    for i, pos in enumerate(positions):
        end = positions[i + 1] if i + 1 < len(positions) else len(text)
        sections.append(text[pos:end])

    # Content before the first match
    if positions[0] > 0:
        sections.insert(0, text[: positions[0]])

    return sections


def _pack_sections(sections: list[str], max_chars: int) -> list[str]:
    """Greedily pack adjacent sections into chunks ≤ max_chars."""
    chunks: list[str] = []
    current = ""

    for section in sections:
        if len(current) + len(section) <= max_chars:
            current += section
        else:
            if current:
                chunks.append(current)
            current = section

    if current:
        chunks.append(current)

    return chunks


def _hard_split(text: str, max_chars: int, overlap: int) -> list[str]:
    """Character-level split with overlap — last resort."""
    if max_chars <= 0:
        raise ValueError("max_chars must be > 0")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must be >= 0 and < max_chars")

    chunks: list[str] = []
    start = 0
    step = max_chars - overlap
    while start < len(text):
        end = min(start + max_chars, len(text))
        chunks.append(text[start:end])
        start = end if end >= len(text) else end - overlap
    return chunks
