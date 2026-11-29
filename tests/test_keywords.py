"""Keyword matching is the gate every post passes through. A regression here
silently changes what the whole dashboard is measuring."""

from __future__ import annotations

import pytest

from common.keywords import match_track, matched_terms


@pytest.mark.parametrize(
    "text",
    [
        "I think AGI is coming fast",
        "superintelligence worries me",
        "AI safety is underrated",
        "this is an existential risk",
    ],
)
def test_si_terms_tagged_si(text):
    assert match_track(text) == "si"


def test_si_wins_over_ai():
    # A post mentioning both tracks is the narrower, more interesting signal.
    assert match_track("ChatGPT is a step toward AGI") == "si"


def test_plain_ai_terms():
    assert match_track("ChatGPT wrote my essay") == "ai"
    assert match_track("my copilot subscription lapsed") == "ai"


def test_alignment_phrasing():
    # "AI alignment" is a keyword; "alignment" alone is not.
    assert match_track("AI alignment research") == "si"
    assert match_track("wheel alignment costs too much") is None


@pytest.mark.parametrize(
    "text",
    [
        "he said hello",          # "AI" inside "said"
        "Magic is real",          # "AGI" inside "Magic"
        "I will gain weight",     # "AI" inside "gain"
        "plain text here",        # "AI" inside "plain"
        "this is villainous",     # "AI" inside "villainous"
        "",
    ],
)
def test_no_substring_false_positives(text):
    assert match_track(text) is None, f"{text!r} should not match"


def test_short_acronyms_are_case_sensitive():
    """Bare AI / AGI / LLM match only in uppercase, by design.

    A case-insensitive \\bai\\b matches the French "j'ai" and the Japanese
    romanisation "ai", both common enough to swamp an English-first dashboard.
    The cost is missing the rare post that writes "ai" in lowercase; the
    benefit is not importing a whole second language as noise. Multi-word
    terms ("artificial intelligence") stay case-insensitive.
    """
    assert match_track("AI is here") == "ai"
    assert match_track("ai is here") is None
    assert match_track("j'ai fini") is None
    # The spelled-out form is case-insensitive.
    assert match_track("artificial intelligence is here") == "ai"
    assert match_track("Artificial Intelligence is here") == "ai"


def test_matched_terms_reports_all():
    terms = matched_terms("ChatGPT and AGI and AI safety")
    assert "ChatGPT" in terms
    assert "AGI" in terms
    assert "AI safety" in terms


def test_matched_terms_length_matches_patterns():
    # Guards the zip(strict=True) in matched_terms: if AI_TERMS and SI_TERMS
    # drift out of sync with the compiled pattern lists, this raises.
    matched_terms("AI")
