"""SM-2 spaced-repetition scheduler (pure functions, no I/O).

Implements the classic **SM-2** algorithm (Piotr Wozniak, SuperMemo) mapped onto
the four review grades exposed by the flashcard UI:

    Again = 0   (complete blackout / wrong)
    Hard  = 3   (correct, serious difficulty)
    Good  = 4   (correct, some hesitation)
    Easy  = 5   (perfect recall)

These map to SM-2 quality values ``q`` of 0/3/4/5. SM-2 treats any ``q < 3`` as
a lapse: repetitions reset to 0 and the card is scheduled again after 1 day. For
``q >= 3`` the interval grows: 1 day on the first success, 6 days on the second,
then ``round(previous_interval * ease_factor)`` thereafter. The ease factor is
updated by the standard SM-2 formula and floored at **1.3**.

The core is a pure ``review(state, grade)`` function so it can be unit-tested
exhaustively without a database; the router/service layer applies the returned
:class:`SrsState` onto a ``Flashcard`` row and computes ``due_at``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# --- Grade constants (values are the SM-2 quality q) ------------------------
GRADE_AGAIN = 0
GRADE_HARD = 3
GRADE_GOOD = 4
GRADE_EASY = 5

#: Grades accepted from the client (button 1..4 -> these values).
VALID_GRADES = frozenset({GRADE_AGAIN, GRADE_HARD, GRADE_GOOD, GRADE_EASY})

#: SM-2 ease-factor floor.
MIN_EASE_FACTOR = 1.3
#: Default ease factor for a brand-new card.
DEFAULT_EASE_FACTOR = 2.5
#: Interval (days) applied on the first and second successful repetitions.
FIRST_INTERVAL_DAYS = 1
SECOND_INTERVAL_DAYS = 6


@dataclass(frozen=True)
class SrsState:
    """The mutable SM-2 state of a single card.

    ``interval_days`` is the number of days until the card is next due;
    ``repetitions`` counts consecutive successful (``>= Good``... actually
    ``>= Hard``, i.e. ``q >= 3``) reviews; ``ease_factor`` is the SM-2 EF.
    """

    ease_factor: float = DEFAULT_EASE_FACTOR
    interval_days: int = 0
    repetitions: int = 0


def _clamp_ease(ef: float) -> float:
    return ef if ef >= MIN_EASE_FACTOR else MIN_EASE_FACTOR


def review(state: SrsState, grade: int) -> SrsState:
    """Return the next :class:`SrsState` after reviewing ``state`` with ``grade``.

    Pure and deterministic. ``grade`` must be one of :data:`VALID_GRADES`
    (0/3/4/5); anything else raises ``ValueError`` so bad input never silently
    corrupts scheduling.

    Rules (classic SM-2):

    - **Ease factor** updates for *every* grade via
      ``EF' = EF + (0.1 - (5-q)*(0.08 + (5-q)*0.02))`` then floored at 1.3.
    - **Lapse** (``q < 3``, i.e. *Again*): ``repetitions`` reset to 0 and the
      interval is reset to 1 day. (The EF penalty from the formula still
      applies.)
    - **Success** (``q >= 3``): ``repetitions`` increments; the interval is
      1 day on the first success, 6 on the second, and
      ``round(interval * EF')`` (using the *updated* EF) thereafter.
    """
    if grade not in VALID_GRADES:
        raise ValueError(
            f"Invalid SM-2 grade {grade!r}; expected one of "
            f"{sorted(VALID_GRADES)}"
        )

    q = grade
    # SM-2 ease-factor update (applies for all grades), then floor at 1.3.
    new_ef = _clamp_ease(
        state.ease_factor + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    )

    if q < 3:
        # Lapse: restart the repetition schedule.
        return SrsState(
            ease_factor=new_ef,
            interval_days=FIRST_INTERVAL_DAYS,
            repetitions=0,
        )

    new_reps = state.repetitions + 1
    if new_reps == 1:
        interval = FIRST_INTERVAL_DAYS
    elif new_reps == 2:
        interval = SECOND_INTERVAL_DAYS
    else:
        interval = max(1, round(state.interval_days * new_ef))

    return SrsState(
        ease_factor=new_ef,
        interval_days=interval,
        repetitions=new_reps,
    )


def next_due(interval_days: int, *, now: datetime | None = None) -> datetime:
    """Return the UTC ``due_at`` for a card scheduled ``interval_days`` out.

    ``now`` defaults to the current UTC time (injectable for tests).
    """
    base = now or datetime.now(timezone.utc)
    return base + timedelta(days=interval_days)
