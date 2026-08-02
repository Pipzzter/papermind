"""Manually re-embed document chunks that have no vector.

The app already does this in the background at startup. Use this script when
that was disabled (``REEMBED_ON_STARTUP=false``), when the startup run was
interrupted, or when the server had no ``OPENAI_API_KEY`` at boot.

Idempotent and resumable — it only selects rows where ``embedding IS NULL``.

    cd backend
    ./.venv/Scripts/python.exe scripts/reembed.py            # backfill everything
    ./.venv/Scripts/python.exe scripts/reembed.py --status   # just report the count
"""

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# Make ``app`` importable when run as a plain script from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.core.logging import setup_logging  # noqa: E402
from app.db.session import async_session_factory  # noqa: E402
from app.services.ingestion.reembed import (  # noqa: E402
    backfill_missing_embeddings,
    count_missing_embeddings,
)


async def _main(status_only: bool) -> int:
    async with async_session_factory() as session:
        missing = await count_missing_embeddings(session)

    print(f"{missing} chunk(s) missing an embedding.")
    if status_only:
        return 0
    if not missing:
        return 0

    if not get_settings().openai_api_key:
        print(
            "OPENAI_API_KEY is not set. Embeddings always use the server's "
            "OpenAI key — set it in backend/.env and re-run.",
            file=sys.stderr,
        )
        return 1

    embedded = await backfill_missing_embeddings()

    async with async_session_factory() as session:
        remaining = await count_missing_embeddings(session)

    print(f"Embedded {embedded} chunk(s); {remaining} still missing.")
    # A non-zero remainder means a batch failed (see the logs) — surface it.
    return 1 if remaining else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--status",
        action="store_true",
        help="report how many chunks need embedding, then exit",
    )
    args = parser.parse_args()

    setup_logging(logging.INFO)
    raise SystemExit(asyncio.run(_main(args.status)))
