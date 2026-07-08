"""Unit tests for the SM-2 spaced-repetition scheduler (pure functions)."""

from datetime import datetime, timezone

import pytest

from app.services.study.srs import (
    DEFAULT_EASE_FACTOR,
    GRADE_AGAIN,
    GRADE_EASY,
    GRADE_GOOD,
    GRADE_HARD,
    MIN_EASE_FACTOR,
    SrsState,
    next_due,
    review,
)


def test_first_good_review_schedules_one_day():
    state = review(SrsState(), GRADE_GOOD)
    assert state.repetitions == 1
    assert state.interval_days == 1
    # Good (q=4) leaves EF unchanged from the default.
    assert state.ease_factor == pytest.approx(DEFAULT_EASE_FACTOR)


def test_second_good_review_schedules_six_days():
    s1 = review(SrsState(), GRADE_GOOD)
    s2 = review(s1, GRADE_GOOD)
    assert s2.repetitions == 2
    assert s2.interval_days == 6


def test_third_good_review_multiplies_by_ease_factor():
    s = SrsState()
    for _ in range(3):
        s = review(s, GRADE_GOOD)
    # reps=3, interval = round(6 * 2.5) = 15
    assert s.repetitions == 3
    assert s.interval_days == 15
    assert s.ease_factor == pytest.approx(2.5)


def test_easy_raises_ease_factor():
    s = review(SrsState(), GRADE_EASY)
    # q=5 -> EF + 0.1
    assert s.ease_factor == pytest.approx(2.6)
    assert s.interval_days == 1
    assert s.repetitions == 1


def test_hard_lowers_ease_factor_but_counts_as_success():
    s = review(SrsState(), GRADE_HARD)
    # q=3 -> EF + (0.1 - 2*(0.08+2*0.02)) = 2.5 - 0.14 = 2.36
    assert s.ease_factor == pytest.approx(2.36)
    assert s.repetitions == 1  # still a success
    assert s.interval_days == 1


def test_again_resets_repetitions_and_interval():
    s = SrsState()
    for _ in range(3):  # build up reps/interval
        s = review(s, GRADE_GOOD)
    assert s.repetitions == 3 and s.interval_days == 15

    lapsed = review(s, GRADE_AGAIN)
    assert lapsed.repetitions == 0
    assert lapsed.interval_days == 1  # reset to 1 day
    # The EF penalty for a lapse (q=0): EF + (0.1 - 5*(0.08+5*0.02)) = -0.8
    assert lapsed.ease_factor == pytest.approx(s.ease_factor - 0.8)


def test_ease_factor_floored_at_min():
    # Repeated Again grades must never push EF below the 1.3 floor.
    s = SrsState()
    for _ in range(10):
        s = review(s, GRADE_AGAIN)
    assert s.ease_factor == pytest.approx(MIN_EASE_FACTOR)
    assert s.ease_factor >= MIN_EASE_FACTOR


def test_interval_never_below_one_day_on_success():
    # A very low EF with a tiny interval must still schedule >= 1 day out.
    low = SrsState(ease_factor=MIN_EASE_FACTOR, interval_days=1, repetitions=5)
    s = review(low, GRADE_GOOD)
    assert s.interval_days >= 1


@pytest.mark.parametrize("bad_grade", [1, 2, 6, -1, 10, 100])
def test_invalid_grade_raises(bad_grade):
    with pytest.raises(ValueError):
        review(SrsState(), bad_grade)


def test_next_due_adds_interval_days():
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    due = next_due(6, now=now)
    assert (due - now).days == 6
