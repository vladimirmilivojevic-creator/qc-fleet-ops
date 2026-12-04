"""Runs once before the API starts in production (Docker CMD and the Vercel build step):
apply database migrations, then load the demo data if the database is empty.
"""

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config

from app import seed
from app.config import settings


def main() -> None:
    print(f"Database: {settings.async_database_url.split('@')[-1].split('?')[0]}")  # host/db only, no password
    command.upgrade(Config(str(Path(__file__).resolve().parent.parent / "alembic.ini")), "head")
    asyncio.run(seed.main())


if __name__ == "__main__":
    main()
