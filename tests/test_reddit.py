"""Reddit collector parsing, without network or credentials.

The credentials are the user's, so CI is the first place `collect()` runs for
real. `parse_listing()` is split out from the HTTP call precisely so the part
that can be got wrong - timestamps, the title/body join, the `since` cutoff,
and above all *not storing usernames* - is tested here instead of discovered
in production.

Response shapes below are Reddit's documented listing format: a `data.children`
array of `{kind, data}` wrappers.
"""

from __future__ import annotations

import datetime as dt

import pytest

from collectors.reddit import SOURCE, _text_of, parse_listing

SINCE = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.UTC)
# 13:00 UTC, comfortably after SINCE.
AFTER_TS = dt.datetime(2026, 11, 30, 13, 0, tzinfo=dt.UTC).timestamp()
BEFORE_TS = dt.datetime(2026, 11, 30, 11, 0, tzinfo=dt.UTC).timestamp()


def listing(*posts: dict) -> dict:
    return {"data": {"children": [{"kind": "t3", "data": p} for p in posts]}}


def post(**over) -> dict:
    """A submission that passes the keyword gate by default."""
    base = {
        "id": "1abc2de",
        "created_utc": AFTER_TS,
        "title": "AI is going to change everything about my job",
        "selftext": "",
        "score": 42,
        "subreddit": "artificial",
        "author": "some_username",
    }
    base.update(over)
    return base


def test_parses_a_submission():
    out = parse_listing(listing(post()), SINCE)
    assert len(out) == 1
    assert out[0].source == SOURCE
    assert out[0].source_id == "1abc2de"
    assert out[0].engagement == 42


def test_author_is_never_stored():
    """The brief forbids storing usernames. `author` is present in every
    Reddit response, so this is one attribute access away from a privacy
    breach that nothing else in the system would catch."""
    out = parse_listing(listing(post(author="real_person_123")), SINCE)
    assert len(out) == 1
    serialised = repr(out[0])
    assert "real_person_123" not in serialised
    assert not hasattr(out[0], "author")


def test_source_id_is_reddits_opaque_id_not_a_url_or_handle():
    out = parse_listing(listing(post(id="1xyz9ab")), SINCE)
    assert out[0].source_id == "1xyz9ab"
    assert "/" not in out[0].source_id
    assert "u_" not in out[0].source_id


def test_epoch_timestamp_becomes_tz_aware_utc():
    out = parse_listing(listing(post()), SINCE)
    assert out[0].created_at.tzinfo is not None
    assert out[0].created_at == dt.datetime(2026, 11, 30, 13, 0, tzinfo=dt.UTC)


def test_posts_older_than_since_are_dropped():
    """Reddit's `t` window is coarse (day), so the real cutoff happens here.
    Without this, a run would re-ingest a whole day every hour."""
    out = parse_listing(listing(post(created_utc=BEFORE_TS)), SINCE)
    assert out == []


def test_missing_or_malformed_timestamp_is_skipped_not_guessed():
    """The hour a post lands in is the entire record. Defaulting to now()
    would file old posts under the current hour and quietly skew the series."""
    assert parse_listing(listing(post(created_utc=None)), SINCE) == []
    assert parse_listing(listing(post(created_utc="not-a-number")), SINCE) == []


def test_post_without_an_id_is_skipped():
    assert parse_listing(listing(post(id=None)), SINCE) == []


def test_title_and_body_are_joined():
    text = _text_of({"title": "AI will take jobs", "selftext": "Here is why."})
    assert text == "AI will take jobs\nHere is why."


def test_link_post_uses_the_title_alone():
    """A link post has no selftext, and its title carries the opinion."""
    text = _text_of({"title": "AI will take jobs", "selftext": ""})
    assert text == "AI will take jobs"
    assert not text.endswith("\n")


@pytest.mark.parametrize("marker", ["[removed]", "[deleted]"])
def test_removed_body_does_not_become_post_text(marker):
    """Moderated posts keep their title but Reddit replaces the body with a
    literal marker. Counting '[removed]' as someone's opinion would be wrong,
    and the keyword gate would not catch it because the title still matches."""
    text = _text_of({"title": "AI and the future of work", "selftext": marker})
    assert text == "AI and the future of work"
    assert marker not in text


def test_non_matching_text_is_gated_out():
    """build_post applies the shared keyword gate, so an off-topic submission
    never reaches the database even though Reddit's search returned it."""
    out = parse_listing(
        listing(post(title="My sourdough starter died", selftext="")), SINCE
    )
    assert out == []


def test_language_is_left_for_the_classifier():
    """Reddit exposes no language field. The classifier backfills it, so this
    must be None rather than an assumed 'en' - the aggregator filters on
    language and a wrong guess would admit non-English posts."""
    out = parse_listing(listing(post()), SINCE)
    assert out[0].language is None


def test_empty_and_malformed_payloads_do_not_raise():
    """A failed query returns something unexpected; it must not take the run
    down, because the other queries' results are still good."""
    assert parse_listing({}, SINCE) == []
    assert parse_listing({"data": {}}, SINCE) == []
    assert parse_listing({"data": {"children": []}}, SINCE) == []
    assert parse_listing({"data": {"children": [{}]}}, SINCE) == []


def test_track_is_assigned_by_the_shared_gate():
    """Superintelligence wins over generic AI, as common.keywords decides."""
    out = parse_listing(
        listing(post(title="Superintelligence is an existential risk")), SINCE
    )
    assert len(out) == 1
    assert out[0].track == "si"


# --- configuration gate -----------------------------------------------------
#
# The pipeline skips a collector that declares itself unconfigured instead of
# letting it raise. Getting this predicate wrong is quiet in opposite ways:
# a false positive records a failed run every hour and makes /api/meta claim
# Reddit is broken; a false negative silently drops a working source.


def _settings_with(monkeypatch, **over):
    from collectors import reddit as mod

    class Fake:
        reddit_client_id = None
        reddit_client_secret = None

    fake = Fake()
    for k, v in over.items():
        setattr(fake, k, v)
    # settings() is lru_cached, so patch the name the module actually calls.
    monkeypatch.setattr(mod, "settings", lambda: fake)


def test_not_configured_without_credentials(monkeypatch):
    from collectors.reddit import configured

    _settings_with(monkeypatch)
    assert configured() is False


@pytest.mark.parametrize(
    "over",
    [{"reddit_client_id": "abc"}, {"reddit_client_secret": "xyz"}],
    ids=["id only", "secret only"],
)
def test_half_configured_is_not_configured(monkeypatch, over):
    """One secret set and the other missing is the likely human error. It must
    read as unconfigured, not as configured-and-failing."""
    from collectors.reddit import configured

    _settings_with(monkeypatch, **over)
    assert configured() is False


def test_configured_with_both_credentials(monkeypatch):
    from collectors.reddit import configured

    _settings_with(monkeypatch, reddit_client_id="abc", reddit_client_secret="xyz")
    assert configured() is True
