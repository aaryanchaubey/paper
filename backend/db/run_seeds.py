"""
Standalone seed runner.

Usage
-----
    # From project root (after alembic upgrade head):
    python -m backend.db.run_seeds

    # Or inside Docker:
    docker compose exec backend python -m backend.db.run_seeds
"""
import asyncio
import logging
import os
import sys

# Ensure project root is on the path when run as a module
_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _root not in sys.path:
    sys.path.insert(0, _root)

from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)

from backend.db.factory import create_all_tables, get_session_factory
from backend.db.seeds import run_seeds


async def main() -> None:
    # Create all tables first (idempotent — IF NOT EXISTS)
    await create_all_tables()
    # Then seed data
    factory = get_session_factory()
    async with factory() as session:
        await run_seeds(session)


if __name__ == "__main__":
    asyncio.run(main())
