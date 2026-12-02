"""The hand-entered survey figures.

These are the only numbers on the dashboard that no pipeline produced and no
pipeline can check. A typo here is invisible: 52 and 25 are both plausible
percentages, and the panel presents whatever it is given as a published fact
next to a link that appears to support it.

So these tests cover the properties that make a figure checkable at all -
it has a link, it names its population, it is a percentage - rather than the
values themselves, which only re-reading the source can confirm.
"""

from __future__ import annotations

import datetime as dt

import pytest

from scripts.seed_surveys import POINTS, _validate


def test_the_seed_list_passes_its_own_validation():
    assert _validate() == []


def test_there_is_something_to_show():
    """An empty list is a legitimate state for the table but not for this
    file: it would mean the figures were lost in an edit."""
    assert len(POINTS) >= 4


@pytest.mark.parametrize("p", POINTS, ids=lambda p: p["question"][:40])
def test_every_figure_is_a_percentage(p):
    assert isinstance(p["value"], float)
    assert 0.0 <= p["value"] <= 100.0


@pytest.mark.parametrize("p", POINTS, ids=lambda p: p["question"][:40])
def test_every_figure_links_to_the_page_it_was_read_from(p):
    """Not the pollster's homepage. The link is the whole mechanism by which
    a reader can tell this panel is not making numbers up."""
    url = p["url"]
    assert url.startswith("https://")
    # A bare domain cannot be the page a specific figure came from.
    path = url.split("://", 1)[1]
    assert "/" in path and len(path.split("/", 1)[1].strip("/")) > 3, url


@pytest.mark.parametrize("p", POINTS, ids=lambda p: p["question"][:40])
def test_every_figure_names_its_population_first(p):
    """"US adults" and "32-country average" are the difference between two
    figures meaning the same thing and meaning very different things, and the
    table has no other column to carry it."""
    population, _, question = p["question"].partition(":")
    assert question.strip(), p["question"]
    assert 0 < len(population) <= 60, population


@pytest.mark.parametrize("p", POINTS, ids=lambda p: p["question"][:40])
def test_publication_dates_are_real_and_not_in_the_future(p):
    published = dt.date.fromisoformat(p["published_at"])
    assert published <= dt.date.today(), p["published_at"]
    # Nothing published before the modern AI survey era belongs here; a date
    # this old is a typo, not a source.
    assert published >= dt.date(2015, 1, 1), p["published_at"]


def test_no_duplicate_figures():
    keys = [(p["publisher"], p["question"]) for p in POINTS]
    assert len(keys) == len(set(keys))


def test_figures_from_one_publisher_and_date_share_a_url():
    """Two figures from the same report must cite the same page. Divergence
    means one of them was pasted from somewhere else."""
    by_report: dict[tuple[str, str], set[str]] = {}
    for p in POINTS:
        by_report.setdefault((p["publisher"], p["published_at"]), set()).add(p["url"])
    for key, urls in by_report.items():
        assert len(urls) == 1, f"{key} cites {len(urls)} different pages: {urls}"
