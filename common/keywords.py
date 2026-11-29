"""The one keyword list. Every collector imports from here.

Two tracks are reported separately throughout the dashboard:
  ai  - general AI talk
  si  - superintelligence / AGI / existential-risk talk

A post matching any SI term is tagged `si`, even if it also matches AI terms,
because the SI conversation is the narrower and more interesting signal.
"""

from __future__ import annotations

import re

# General AI conversation.
AI_TERMS: tuple[str, ...] = (
    "AI",
    "artificial intelligence",
    "ChatGPT",
    "Claude",
    "Gemini",
    "Copilot",
    "LLM",
    "AI agents",
    "AI jobs",
    "AI art",
    "AI side hustle",
    "make money with AI",
    "AI girlfriend",
)

# Superintelligence / AGI / risk conversation.
SI_TERMS: tuple[str, ...] = (
    "AGI",
    "superintelligence",
    "superintelligent",
    "AI safety",
    "AI doom",
    "AI alignment",
    "existential risk",
)

ALL_TERMS: tuple[str, ...] = AI_TERMS + SI_TERMS

# Terms that are too short or too ambiguous to match as bare substrings.
# "AI" matches "said", "AGI" matches "magic" - these need word boundaries,
# and even then produce false positives the classifier's `is_about_ai`
# field is there to catch.
_SHORT_TERMS = {"AI", "AGI", "LLM"}


def _pattern(term: str) -> re.Pattern[str]:
    if term in _SHORT_TERMS:
        # Bare acronym, case-SENSITIVE, with boundaries: matches "AI" but
        # not "ai" in "said" or "Ai" in a name.
        return re.compile(rf"\b{re.escape(term)}\b")
    return re.compile(rf"\b{re.escape(term)}\b", re.IGNORECASE)


_AI_PATTERNS = [_pattern(t) for t in AI_TERMS]
_SI_PATTERNS = [_pattern(t) for t in SI_TERMS]


def match_track(text: str) -> str | None:
    """Return 'si', 'ai', or None if the text matches no keyword.

    SI wins over AI when both match.
    """
    if not text:
        return None
    for pat in _SI_PATTERNS:
        if pat.search(text):
            return "si"
    for pat in _AI_PATTERNS:
        if pat.search(text):
            return "ai"
    return None


def matched_terms(text: str) -> list[str]:
    """Every keyword present, for debugging a collector's recall."""
    out = []
    for term, pat in zip(ALL_TERMS, _AI_PATTERNS + _SI_PATTERNS, strict=True):
        if pat.search(text or ""):
            out.append(term)
    return out


# Search-based collectors (YouTube, HN, Bluesky search mode) cannot issue one
# query per term on a free quota. These are the queries actually sent; the
# full list above is then used to tag the track and drop non-matches.
SEARCH_QUERIES: tuple[str, ...] = (
    "AI",
    "artificial intelligence",
    "ChatGPT",
    "AGI",
    "superintelligence",
    "AI jobs",
    "AI safety",
)
