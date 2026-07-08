"""Fire-and-forget background runner for study generation.

The router creates a study artifact (status ``pending``) inside the request,
commits, and then hands the id here. We spawn a scoped ``asyncio.create_task``
that opens its **own** ``AsyncSession`` (via the app session factory, never the
request session — the request is already returning to the client) and runs the
matching ``generate_*`` coroutine. Each generator persists its own status
transitions and never raises out, so the task body just needs to keep a strong
reference to the task until it finishes (otherwise the event loop may GC it).

This is intentionally simpler than the ingestion queue: study generation is
short-ish, per-user, and low-volume, so a bounded worker pool would be
over-engineering. If throughput ever matters, this is the seam to swap in a
queue.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import async_session_factory
from app.services.study import generation

logger = logging.getLogger(__name__)

# Keep strong refs to in-flight tasks so they aren't garbage-collected mid-run
# (asyncio only holds a weak reference to tasks).
_BACKGROUND_TASKS: set[asyncio.Task] = set()

# Injectable session factory (tests can point this at the test DB). Defaults to
# the app-wide factory that opens fresh sessions.
_session_factory: async_sessionmaker[AsyncSession] = async_session_factory


def set_session_factory(
    factory: async_sessionmaker[AsyncSession] | None,
) -> None:
    """Override the session factory used by background generation (for tests).

    Passing ``None`` resets to the default app session factory.
    """
    global _session_factory
    _session_factory = factory or async_session_factory


async def _run_in_session(
    work: Callable[[AsyncSession], Awaitable[None]],
) -> None:
    async with _session_factory() as session:
        await work(session)


def _spawn(coro: Awaitable[None]) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _BACKGROUND_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_TASKS.discard)
    return task


def start_guide_generation(guide_id: int, api_key: str) -> asyncio.Task:
    """Kick off study-guide generation in the background; return the task."""
    return _spawn(
        _run_in_session(
            lambda s: generation.generate_study_guide(s, guide_id, api_key)
        )
    )


def start_quiz_generation(
    quiz_id: int, api_key: str, *, num_questions: int, question_mix: str
) -> asyncio.Task:
    """Kick off quiz generation in the background; return the task."""
    return _spawn(
        _run_in_session(
            lambda s: generation.generate_quiz(
                s,
                quiz_id,
                api_key,
                num_questions=num_questions,
                question_mix=question_mix,
            )
        )
    )


def start_deck_generation(
    deck_id: int, api_key: str, *, max_cards: int
) -> asyncio.Task:
    """Kick off flashcard-deck generation in the background; return the task."""
    return _spawn(
        _run_in_session(
            lambda s: generation.generate_deck(
                s, deck_id, api_key, max_cards=max_cards
            )
        )
    )
