"""Guards on the auto-labeller, none of which call the API.

The expensive mistakes this file is here to prevent are both quiet ones:
overwriting a human's judgement with a model's guess, and losing track of
which is which - at which point "agreement with a model" starts being read
as "accuracy".
"""

from __future__ import annotations

import json

import pytest

from scripts.autolabel_testset import (
    BATCH_SIZE,
    GRADER_MODEL,
    LABEL_FIELDS,
    load,
    needs_label,
    write,
)


def row(**over) -> dict:
    base = {
        "post_id": 1,
        "text": "AI is going to change everything",
        "is_about_ai": None,
        "emotion": None,
        "stance": None,
        "intensity": None,
        "topics": None,
    }
    base.update(over)
    return base


def test_unlabelled_rows_need_labelling():
    assert needs_label(row()) is True


def test_human_labels_are_never_overwritten():
    """A person's judgement outranks the grader's, always. Hand-labelling a
    subset later must only improve the set, never be undone by a rerun."""
    human = row(is_about_ai=True, emotion="fear", label_source="human")
    assert needs_label(human) is False


def test_a_half_filled_human_row_is_still_left_alone():
    """Even if a human row is missing fields, it is theirs to finish."""
    partial = row(is_about_ai=True, emotion=None, label_source="human")
    assert needs_label(partial) is False


def test_model_labelled_rows_are_not_relabelled():
    done = row(is_about_ai=True, emotion="fear", label_source=f"auto:{GRADER_MODEL}")
    assert needs_label(done) is False


def test_a_row_missing_emotion_is_incomplete():
    assert needs_label(row(is_about_ai=True, emotion=None)) is True


def test_grader_differs_from_the_production_classifier():
    """Two runs of the same model would measure self-consistency, which is
    not the question being asked."""
    from common.config import settings

    assert GRADER_MODEL != settings().classifier_model


def test_grader_is_priced_so_the_cap_can_see_it():
    """A model missing from the price table cannot be billed against the
    monthly cap at all, which would make the cap silently wrong."""
    from classifier.cost import price_for

    assert price_for(GRADER_MODEL).input > 0


def test_batch_size_is_small_enough_to_lose_little():
    """A batch that overruns max_tokens loses every label in it."""
    assert 1 <= BATCH_SIZE <= 16


def test_label_fields_are_what_coerce_produces():
    """The rubric's schema uses short keys ("ai", "e", "t"); _coerce maps them
    to the long names used here. Writing the raw response keys straight into
    the test set produces empty labels and bills for them - which is what
    this assertion originally caught."""
    from classifier.runner import _coerce

    coerced = _coerce(
        {"i": 0, "ai": True, "e": "fear", "e2": "none", "t": ["jobs"],
         "s": "avoiding", "n": 4, "em": [], "k": [], "l": "en"}
    )
    assert coerced is not None
    for field in LABEL_FIELDS:
        assert field in coerced, f"{field} is not produced by _coerce"


def test_round_trip_preserves_rows_and_unicode(tmp_path):
    path = tmp_path / "t.jsonl"
    rows = [row(post_id=1, text="AI 🤖 と仕事"), row(post_id=2)]
    write(path, rows)
    back = load(path)
    assert back == rows
    assert "🤖" in path.read_text(encoding="utf-8")


def test_comments_and_blank_lines_are_skipped(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_text(
        "// a note\n\n" + json.dumps(row()) + "\n", encoding="utf-8"
    )
    assert len(load(path)) == 1


def test_missing_testset_explains_how_to_make_one(tmp_path):
    with pytest.raises(SystemExit) as caught:
        load(tmp_path / "nope.jsonl")
    assert "export_testset" in str(caught.value)
