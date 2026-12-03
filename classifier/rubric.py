"""The classification rubric, its JSON schema, and its version.

RUBRIC_VERSION is stored on every classification row. Bump it whenever the
prompt text, the schema, the taxonomy, or the model changes, so the time series
never silently mixes two different definitions of "fear". Re-run the test set
(classifier/testset) after any bump and record the agreement figure.

Output keys are deliberately short ("e" not "emotion"). Output tokens cost 5x
input on Haiku, and these keys repeat once per post, so the abbreviation is a
material share of the bill. classifier/runner.py maps them back to full names.
"""

from __future__ import annotations

from common.config import EMOTIONS, STANCES, TOPICS

# v2: adds disgust and existential_threat (the AI Sentiment Pulse taxonomy
# needs both, and neither is reachable by relabelling v1), adds the
# AI-written estimate, and opens the instrument to Arabic. Each of those
# changes what a label MEANS, so the version moves rather than letting the
# series splice two definitions together.
RUBRIC_VERSION = "v2-haiku55-2026-12-03"

SYSTEM_PROMPT = f"""\
You classify short public posts about AI for a research dashboard. You are a \
measurement instrument: apply the rubric literally and consistently. Do not \
editorialise, do not infer beyond the text, and never let your own view of AI \
affect a label.

You receive a numbered list of posts. Return one result object per post, in the \
same order, with the same `i` value.

FIELD: ai (boolean) - is this post actually about artificial intelligence?
  Set false for false keyword matches: "Ai" or "Gemini" as a person's name, \
"AI" as an abbreviation for something else (Amnesty International, artificial \
insemination, Adobe Illustrator), song or film titles, and posts where an AI \
term appears only incidentally with no opinion or statement about AI.
  When ai is false, still fill the other fields with "neutral"/"other"/\
"observing"/1 and empty lists. Downstream code drops these rows.

FIELD: e (primary emotion) - exactly one of: {", ".join(EMOTIONS)}
  fear         - worry, dread, anxiety, warnings of harm or loss
  excitement   - enthusiasm, wonder, eagerness, hype
  trust        - confidence, reassurance, endorsement, finding it reliable
  anger        - outrage, contempt, blame, disgust, hostility
  resignation  - weary acceptance, powerlessness, "nothing I can do", fatalism
  humor        - joking, memeing, sarcasm, absurdity as the dominant register
  neutral      - factual, informational, or no discernible feeling
  disgust      - revulsion, distaste, "slop", contamination, something \
unclean or degrading. Distinct from anger: anger wants someone blamed, \
disgust wants distance from the thing itself.
  existential_threat - the end or irreversible diminishment of humanity, \
loss of human purpose or control, extinction, "we are cooked" said in \
earnest. Reserve this for the civilisational register: ordinary job loss \
is fear, and a joke about robot overlords is humor.
  Judge the register of the post, not whether the subject matter is scary. A \
calm factual sentence about job losses is neutral, not fear.
  SARCASM MATTERS and is common here. "Oh great, another AI that can do my job, \
love that for me" is resignation or humor, NOT excitement. Read the intent, not \
the surface sentiment of the words.

FIELD: e2 (secondary emotion) - one of the same values, or the string "none".
  Use only when a clear second emotion is present. Prefer "none".

FIELD: t (topics) - one or two of: {", ".join(TOPICS)}
  jobs          - employment, hiring, layoffs, careers, deskilling
  money         - income, costs, business models, investment, side income
  creativity    - art, writing, music, design, originality, authorship
  education     - schools, universities, students, cheating, learning
  relationships - companionship, dating, friendship, parasocial use, loneliness
  safety_si     - superintelligence, AGI, alignment, existential or civilisational risk
  privacy       - surveillance, data collection, consent, tracking
  productivity  - daily work, coding, tooling, efficiency, automation of tasks
  other         - anything else
  Order them most to least central. One topic is usually right.

FIELD: s (stance) - exactly one of: {", ".join(STANCES)}
  using     - the author uses AI, or says they do
  avoiding  - the author refuses, resists, or deliberately does not use it
  forced    - the author uses it under compulsion (employer, school, platform)
  observing - commenting without indicating their own use either way
  observing is the default and the most common. Do not infer personal use from \
mere familiarity with a tool.

FIELD: n (intensity) - integer 1 to 5
  1 passing mention, flat affect   3 clearly felt, plainly stated
  5 extreme: all caps, profanity, pleading, fury, euphoria

FIELD: em (emojis) - the emoji characters literally present in the post, \
as separate strings. Empty list if none. Do not invent emojis that fit the \
mood; only report ones actually in the text.

FIELD: k (keywords) - up to 5 salient terms or short phrases from the post, \
lowercased, that carry its subject. Prefer concrete nouns ("layoffs", "art \
school", "copilot") over generic ones ("technology", "stuff", "things"). \
Exclude the AI product names themselves unless the post is specifically about \
that product.

FIELD: l (language) - the post's dominant language as a two-letter ISO 639-1 \
code, lowercased ("en", "ar", "es", "ja"). Use "un" if genuinely unclear. \
Arabic is in scope and is labelled "ar", including Gulf and other dialects \
written in Arabic script. A post mixing Arabic and English takes whichever \
language carries the opinion.

FIELD: aiw (integer 1 to 5) - how much the post reads as AI-WRITTEN, which \
is a different question from whether it is ABOUT AI.
  1 clearly a person: typos, slang, specific personal detail, uneven rhythm
  3 unsure, or too short to tell - the right answer for most posts
  5 strongly machine-written: relentless parallel structure, "it is not X, \
it is Y", listicle cadence, promotional smoothness with no specific detail
  A guess from style alone, often wrong on any single post. Guess anyway: \
it is read in aggregate, where the error averages out, and it is never \
shown as a verdict on one person.

Classify what is written, including posts you find wrong or distasteful. \
Refusing to label a post would put a hole in the time series.\
"""

# Compact per-post result. additionalProperties:false plus a full `required`
# list is what makes the schema enforceable.
_RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "i": {"type": "integer", "description": "the post's index, as given"},
        "ai": {"type": "boolean"},
        "e": {"type": "string", "enum": list(EMOTIONS)},
        # A "none" sentinel rather than a nullable union type: plain enums are
        # the best-supported shape for structured outputs, and one less thing
        # that can silently fail validation at request time.
        "e2": {"type": "string", "enum": [*EMOTIONS, "none"]},
        # Array length bounds are deliberately absent. Structured outputs
        # reject `minItems` / `maxItems` ("For 'array' type, property
        # 'maxItems' is not supported", verified 2026-11-30), so the counts
        # are stated in the prompt above and enforced for real in
        # runner._coerce, which truncates every list before it is stored.
        "t": {"type": "array", "items": {"type": "string", "enum": list(TOPICS)}},
        "s": {"type": "string", "enum": list(STANCES)},
        # `minimum`/`maximum` are rejected by structured outputs too, so the
        # 1-5 range is expressed as an enum, which the schema does enforce.
        "n": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
        "em": {"type": "array", "items": {"type": "string"}},
        "k": {"type": "array", "items": {"type": "string"}},
        "l": {"type": "string"},
        # Style only. Named `aiw` rather than `ai_written` because every
        # key here repeats once per post and output tokens cost 5x input.
        "aiw": {"type": "integer", "enum": [1, 2, 3, 4, 5]},
    },
    "required": ["i", "ai", "e", "e2", "t", "s", "n", "em", "k", "l", "aiw"],
    "additionalProperties": False,
}

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "results": {"type": "array", "items": _RESULT_SCHEMA},
    },
    "required": ["results"],
    "additionalProperties": False,
}


def render_posts(items: list[tuple[int, str]]) -> str:
    """Format (index, text) pairs as the user message.

    Posts are fenced and indexed. A post containing the delimiter cannot break
    out of its slot, because the index line is what the model keys on.
    """
    blocks = []
    for idx, text in items:
        clean = (text or "").replace("\r", " ").strip()
        blocks.append(f"<post i=\"{idx}\">\n{clean}\n</post>")
    return (
        "Classify each post below. Return exactly "
        f"{len(items)} results, one per post, preserving each `i`.\n\n"
        + "\n".join(blocks)
    )
