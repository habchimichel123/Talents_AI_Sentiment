"""The one keyword list. Every collector imports from here.

Two tracks are reported separately throughout the dashboard:
  ai  - general AI talk
  si  - superintelligence / AGI / existential-risk talk

English and Arabic are both in scope. The Arabic terms are not translations
of the English ones: "AI" is written out in full far more often in Arabic
(الذكاء الاصطناعي), the abbreviation الذكاء الاصطناعي has no short form in
common use, and Latin-script product names (ChatGPT, Claude) appear inside
otherwise-Arabic posts, so those already match. Arabic script has no case,
so the case-sensitivity rule that protects bare "AI" does not apply to them.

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

# Arabic, general AI conversation. Word boundaries behave differently here:
# Arabic attaches the definite article and prepositions directly to the word
# (الذكاء, بالذكاء), so these are matched as substrings rather than with \b,
# which would miss every inflected form. The phrases are long enough that
# substring matching does not produce the false positives bare "AI" would.
AI_TERMS_AR: tuple[str, ...] = (
    "الذكاء الاصطناعي",      # artificial intelligence
    "ذكاء اصطناعي",          # artificial intelligence, indefinite
    "الذكاء الصناعي",        # common alternate spelling
    "تشات جي بي تي",         # ChatGPT, transliterated
    "الروبوتات الذكية",      # smart robots
    "التعلم الالي",          # machine learning
    "التعلم الآلي",          # machine learning, with hamza
    "النماذج اللغوية",       # language models
)

# Arabic, superintelligence / risk conversation.
SI_TERMS_AR: tuple[str, ...] = (
    "الذكاء الاصطناعي العام",    # artificial general intelligence
    "الذكاء الخارق",             # superintelligence
    "التفوق الذكائي",            # superintelligence, alternate
    "مخاطر الذكاء الاصطناعي",    # risks of AI
    "سلامة الذكاء الاصطناعي",    # AI safety
    "الخطر الوجودي",             # existential risk
    "تهديد وجودي",               # existential threat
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

# ALL_TERMS is derived from the compiled specs below, not written out by
# hand, so it cannot fall out of step with them.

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


def _ar_pattern(term: str) -> re.Pattern[str]:
    """Arabic terms, matched as substrings.

    `\\b` is defined against ASCII word characters, so in Python it does not
    fire where an Arabic word meets an attached article or preposition -
    بالذكاء الاصطناعي would not match a \\b-anchored الذكاء الاصطناعي. These
    phrases are long and specific, so a substring match is safe.
    """
    return re.compile(re.escape(term))


# One ordered list of (term, pattern) per track, and everything else derived
# from it.
#
# These used to be two parallel sequences - a tuple of terms and a list of
# patterns - zipped together by position. Adding the Arabic terms put them in
# different orders (terms grouped by language, patterns grouped by track),
# and because both lists were still the same LENGTH, `strict=True` could not
# see it: matched_terms silently reported the wrong term for every match.
_AI_SPEC: list[tuple[str, re.Pattern[str]]] = [
    *((t, _pattern(t)) for t in AI_TERMS),
    *((t, _ar_pattern(t)) for t in AI_TERMS_AR),
]
_SI_SPEC: list[tuple[str, re.Pattern[str]]] = [
    *((t, _pattern(t)) for t in SI_TERMS),
    *((t, _ar_pattern(t)) for t in SI_TERMS_AR),
]

_AI_PATTERNS = [pat for _, pat in _AI_SPEC]
_SI_PATTERNS = [pat for _, pat in _SI_SPEC]

ALL_TERMS: tuple[str, ...] = tuple(t for t, _ in (*_AI_SPEC, *_SI_SPEC))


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
    # Iterate the specs directly: a term and its pattern travel together, so
    # there is no ordering to get wrong.
    for term, pat in (*_AI_SPEC, *_SI_SPEC):
        if pat.search(text or ""):
            out.append(term)
    return out


# Search-based collectors (YouTube, HN, Bluesky search mode) cannot issue one
# query per term on a free quota. These are the queries actually sent; the
# full list above is then used to tag the track and drop non-matches.
# Arabic queries are sent to the same endpoints as the English ones. Kept
# separate so a collector that cannot search non-Latin text (or a source with
# no Arabic presence worth the request budget) can use SEARCH_QUERIES alone.
SEARCH_QUERIES_AR: tuple[str, ...] = (
    "الذكاء الاصطناعي",
    "الذكاء الخارق",
    "مخاطر الذكاء الاصطناعي",
)

SEARCH_QUERIES: tuple[str, ...] = (
    "AI",
    "artificial intelligence",
    "ChatGPT",
    "AGI",
    "superintelligence",
    "AI jobs",
    "AI safety",
)
