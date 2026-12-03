"""Settings, loaded from the environment (.env locally, Render env vars in prod)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default).strip()


def _int(key: str, default: int) -> int:
    raw = _env(key)
    return int(raw) if raw else default


def _dec(key: str, default: str) -> Decimal:
    raw = _env(key)
    return Decimal(raw if raw else default)


# Languages the instrument reports on. A dimension of the aggregate, not a
# filter: see migration 004 and tests/test_language_dimension.py for why the
# two are kept apart rather than averaged.
LANGUAGES: tuple[str, ...] = ("en", "ar")

@dataclass(frozen=True)
class Settings:
    database_url: str
    anthropic_api_key: str
    classifier_model: str
    monthly_usd_cap: Decimal
    max_posts_per_source_per_hour: int
    max_posts_per_hour: int
    classify_batch_size: int
    bluesky_mode: str
    bluesky_identifier: str
    bluesky_app_password: str
    bluesky_sample_seconds: int
    youtube_api_key: str
    reddit_client_id: str
    reddit_client_secret: str
    api_port: int
    cors_origins: tuple[str, ...]

    # Languages counted in hourly_mood. The brief scopes v1 to English and
    # adds a second language in Phase 3; collection is language-agnostic, so
    # widening this and re-running the aggregator backfills the new language
    # over any history whose posts are still classified.
    # Posts whose language is unknown are excluded rather than assumed English.
    # Both are reported, and kept apart rather than averaged: see the
    # `language` dimension added in migration 004.
    aggregate_languages: tuple[str, ...] = LANGUAGES

    # Posts whose text is older than this have `text` nulled. Aggregates survive.
    text_retention_days: int = 30
    # A slice thinner than this is hidden in the UI rather than shown as noise.
    min_slice_posts: int = 30
    # Text sent to the classifier is truncated here. Keeps cost predictable and
    # stops one pathological post from blowing a batch's token budget.
    max_text_chars: int = 600
    # Wikimedia 403s clients whose User-Agent carries no contact, with
    # "Please respect our robot policy" - verified 2026-12-02, where the same
    # request succeeded only once a contact URL was present. The repo is the
    # contact: it is already public, and it is the right place for anyone
    # upset about our traffic to find out what we are doing and complain.
    # Deliberately NOT an email address.
    user_agent: str = (
        "ai-mood-dashboard/0.1 "
        "(+https://github.com/habchimichel123/Talents_AI_Sentiment)"
    )


LOCAL_DATABASE_URL = "postgresql://aimood:aimood@localhost:5433/aimood"


def _database_url() -> str:
    """DATABASE_URL, defaulting to the local docker-compose database.

    The default applies only off-platform. On Render, falling back to
    localhost turns a missing environment variable into a confusing
    "connection refused on 127.0.0.1:5433" after a minute of retries, which
    looks like a database outage rather than unset config. Render sets RENDER
    in every service, so a missing URL there fails immediately and says why.
    """
    url = _env("DATABASE_URL")
    if url:
        return url
    if _env("RENDER"):
        raise RuntimeError(
            "DATABASE_URL is not set. On Render it should come from the "
            "database via `fromDatabase` in render.yaml, or be pasted from the "
            "Postgres instance's Internal Database URL. Refusing to fall back "
            "to localhost."
        )
    return LOCAL_DATABASE_URL


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings(
        database_url=_database_url(),
        anthropic_api_key=_env("ANTHROPIC_API_KEY"),
        classifier_model=_env("CLASSIFIER_MODEL", "claude-haiku-5-5"),
        monthly_usd_cap=_dec("CLASSIFIER_MONTHLY_USD_CAP", "10.00"),
        max_posts_per_source_per_hour=_int("MAX_POSTS_PER_SOURCE_PER_HOUR", 100),
        # The cost ceiling, shared across sources. Every collected post is
        # eventually classified, and classification is the only thing here
        # that costs money (~$0.000056/post measured). A PER-SOURCE cap means
        # adding a source multiplies spend: at 100/source/hour, three sources
        # already run ~$12/month against a $10 cap, and seven would be ~$28.
        # The governor would then stop classifying partway through the month
        # and the dashboard would quietly freeze.
        #
        # So the budget is global and sources divide it. 200/hour is about
        # $8/month, which leaves headroom under the cap.
        max_posts_per_hour=_int("MAX_POSTS_PER_HOUR", 200),
        classify_batch_size=_int("CLASSIFY_BATCH_SIZE", 25),
        bluesky_mode=_env("BLUESKY_MODE", "jetstream"),
        bluesky_identifier=_env("BLUESKY_IDENTIFIER"),
        bluesky_app_password=_env("BLUESKY_APP_PASSWORD"),
        bluesky_sample_seconds=_int("BLUESKY_SAMPLE_SECONDS", 120),
        youtube_api_key=_env("YOUTUBE_API_KEY"),
        reddit_client_id=_env("REDDIT_CLIENT_ID"),
        reddit_client_secret=_env("REDDIT_CLIENT_SECRET"),
        api_port=_int("API_PORT", 8000),
        cors_origins=tuple(
            o.strip() for o in _env("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()
        ),
    )


# ---- Taxonomy. The classifier's rubric and the SQL aggregator share these. ----

EMOTIONS: tuple[str, ...] = (
    "fear",
    "excitement",
    "trust",
    "anger",
    "resignation",
    "humor",
    "neutral",
    # Added in rubric v2 to match the AI Sentiment Pulse taxonomy, which
    # treats these as distinct from anger and fear rather than shades of
    # them. They are not reachable by relabelling the five above, which is
    # why the rubric version had to change rather than the display only.
    "disgust",
    "existential_threat",
)

TOPICS: tuple[str, ...] = (
    "jobs",
    "money",
    "creativity",
    "education",
    "relationships",
    "safety_si",
    "privacy",
    "productivity",
    "other",
)

STANCES: tuple[str, ...] = ("using", "avoiding", "forced", "observing")

TRACKS: tuple[str, ...] = ("ai", "si")

SOURCES: tuple[str, ...] = (
    "bluesky",
    "youtube",
    "hackernews",
    "reddit",
    "mastodon",
)

# Fixed emotion -> hue mapping. The dashboard and, later, the art layer both
# read this, so a colour never means two different things.
#
# These are not hand-picked: they are steps from a validated categorical theme,
# checked with a palette validator for lightness band, chroma floor,
# colour-vision-deficiency separation, normal-vision separation and contrast,
# in both light and dark mode.
#
# EMOTION_STACK_ORDER is part of the validation, not a cosmetic choice. Seven
# categorical hues cannot all be told apart from each other at once (red vs
# orange and magenta vs aqua both fail), so the charts are built so that only
# ADJACENT segments ever touch, and this order is the one whose adjacent pairs
# pass. Reordering it silently breaks accessibility. Re-run the validator if
# you change either dict.
#
# Two caveats the validator raised, both handled in the UI:
#   - light mode: four fills are under 3:1 against white, so every segment
#     carries a visible label and a table view is available.
#   - dark mode: anger/neutral sit in the 6-8 CVD band, legal only with
#     secondary encoding - hence the direct labels and 2px segment gaps.
# Stack order is a PALETTE decision, not an alphabetical one: the validator
# checks adjacent pairs, so the order is what makes neighbouring segments
# tellable apart. Verified in both themes with the dataviz validator -
# "existential_threat" sits between humor and disgust because olive next to
# yellow failed the colourblind separation check in dark mode (3.3 deltaE).
EMOTION_STACK_ORDER: tuple[str, ...] = (
    "fear",
    "excitement",
    "neutral",
    "anger",
    "trust",
    "resignation",
    "humor",
    "existential_threat",
    "disgust",
)

EMOTION_COLORS: dict[str, str] = {
    "fear": "#6a4ce2",
    "excitement": "#f47230",
    "neutral": "#00b894",
    "anger": "#ec4647",
    "trust": "#257de0",
    "resignation": "#ee7fac",
    "humor": "#f2a600",
    "existential_threat": "#9b3d7a",
    "disgust": "#7d8a3c",
}

EMOTION_COLORS_DARK: dict[str, str] = {
    "fear": "#9887ef",
    "excitement": "#e76624",
    "neutral": "#00a888",
    "anger": "#eb6263",
    "trust": "#338ced",
    "resignation": "#e24d8b",
    "humor": "#d28e05",
    "existential_threat": "#b25596",
    "disgust": "#96a243",
}

# The AI Sentiment Pulse identity: five emotions, each with its own visual
# behaviour in the artwork. Our rubric records nine, because collapsing to
# five at classification time would throw away distinctions we cannot get
# back - anger and resignation are not the same thing, and a year of history
# that conflated them could never be separated again.
#
# So nine are STORED and five are SHOWN, and this is the mapping. It is
# deliberately lossy in one direction only: every one of the nine has exactly
# one home, so the five shares always sum to the whole and nothing is
# silently dropped.
PULSE_EMOTIONS: tuple[str, ...] = (
    "excitement",
    "anxiety",
    "disgust",
    "existential_threat",
    "indifference",
)

PULSE_FROM_EMOTION: dict[str, str] = {
    "excitement": "excitement",
    # Trust reads as a positive orientation toward AI, which is the pole
    # "excitement" occupies in the five-emotion scheme.
    "trust": "excitement",
    "fear": "anxiety",
    "anger": "disgust",
    "disgust": "disgust",
    "existential_threat": "existential_threat",
    "neutral": "indifference",
    "resignation": "indifference",
    "humor": "indifference",
}

# Each Pulse emotion's behaviour in the artwork, as described in the shared
# prototype. Held here rather than in the frontend so the API can serve it
# and the two cannot drift.
PULSE_BEHAVIOUR: dict[str, dict[str, str]] = {
    "excitement": {"motion": "rise", "label_en": "Excitement", "label_ar": "حماس"},
    "anxiety": {"motion": "tremble", "label_en": "Anxiety", "label_ar": "قلق"},
    "disgust": {"motion": "crack", "label_en": "Disgust", "label_ar": "اشمئزاز"},
    "existential_threat": {
        "motion": "void",
        "label_en": "Existential threat",
        "label_ar": "التهديد الوجودي",
    },
    "indifference": {"motion": "drift", "label_en": "Indifference", "label_ar": "اللامبالاة"},
}

# How each platform's audience is skewed. Shown next to every per-source chart,
# because pretending these are comparable populations would be dishonest.
# How often the data actually refreshes, in hours.
#
# The pipeline's cron asks for hourly, and GitHub Actions does not deliver
# it: scheduled workflows on free runners are best-effort and get dropped
# under load. Measured 2026-12-02 - two scheduled runs fired in 46 hours,
# neither at the requested minute. So the honest figure is about once a day.
#
# Everything that makes a claim about freshness reads this: the line under
# the title, the "is it late?" thresholds in the live strip, and the health
# endpoint's staleness flag. They disagreed before - the page said "Updated
# hourly" while the health check called anything over 3 hours stale and the
# data was a day old - and nothing noticed, because each number was written
# separately. One constant now, so being wrong about it is one edit to fix.
EXPECTED_UPDATE_HOURS: int = 24

# The same skew notes in Arabic. Served alongside the English rather than
# translated in the frontend: they are the honesty disclaimer the brief is
# most insistent about, and a client-side translation can go missing quietly
# while the English still renders and looks complete.
SOURCE_LABELS_AR: dict[str, str] = {
    "bluesky": "بلوسكاي - ميل تقني، متبنون مبكرون، ميول يسارية",
    "youtube": "تعليقات يوتيوب - جمهور عام، يميل إلى ردود الفعل على إطار الفيديو",
    "hackernews": "هاكر نيوز - محترفو برمجيات، ميل صناعي قوي",
    "reddit": (
        "ريديت - واسع لكنه مُشكَّل بالمجتمعات الفرعية؛ المنشورات فقط دون "
        "سلاسل التعليقات، فهو ما ينشره الناس لا كيف يتجادلون"
    ),
    "mastodon": (
        "ماستودون - الفيديفيرس، ميل إلى المصادر المفتوحة والخصوصية؛ مجموع "
        "من خطوط الوسوم، أي المنشورات التي اختار كاتبها وسمها فقط"
    ),
    "gdelt": (
        "جي دي إي إل تي - عناوين أخبار لا أشخاص: هذه طريقة المؤسسات في تأطير "
        "الذكاء الاصطناعي، وهي شيء مختلف عن شعور الناس تجاهه"
    ),
}

SOURCE_LABELS: dict[str, str] = {
    "bluesky": "Bluesky - tech-forward, early-adopter, left-leaning skew",
    "youtube": "YouTube comments - broad audience, skews toward reactions to video framing",
    "hackernews": "Hacker News - software professionals, strong industry skew",
    "reddit": (
        "Reddit - broad but subreddit-shaped; submissions only, not comment "
        "threads, so this is what people post rather than how they argue"
    ),
    "mastodon": (
        "Mastodon - fediverse, open-source and privacy-minded skew; collected "
        "from hashtag timelines, so only posts the author chose to tag"
    ),
}
