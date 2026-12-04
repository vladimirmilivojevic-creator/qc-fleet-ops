"""Test setup.

Tests use SQLite by default (no services needed). CI runs the same tests against PostgreSQL by setting
DATABASE_URL. The demo data is seeded once and copied back before every test, so tests are independent:
- SQLite: copy the seeded database file.
- PostgreSQL: keep a copy of every table in a "template" schema and restore it with TRUNCATE + INSERT.

Automatic clock advancing is off: tests move the simulated fleet forward explicitly with `advance()`.
"""

import asyncio
import os
import shutil
from datetime import timedelta
from pathlib import Path

# Settings are read at import time, so configure the environment first.
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ["DB_POOL"] = "false"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["AUTO_CREATE_TABLES"] = "false"
os.environ["SEED_DEMO_DATA"] = "false"  # the fixtures below seed the database
os.environ["SIM_AUTO_ADVANCE"] = "false"
os.environ["SIM_MAX_CATCHUP_TICKS"] = "500"
os.environ["SLACK_WEBHOOK_URL"] = ""
os.environ["DISCORD_WEBHOOK_URL"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import clock  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import DEMO_PASSWORD, seed_demo  # noqa: E402

IS_SQLITE = os.environ["DATABASE_URL"].startswith("sqlite")
SQLITE_FILE = Path("test.db")
SQLITE_TEMPLATE = Path("test-template.db")
TABLES = [t.name for t in Base.metadata.sorted_tables]


async def create_and_seed() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with SessionLocal() as db:
        await seed_demo(db)


async def save_pg_template() -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS template CASCADE"))
        await conn.execute(text("CREATE SCHEMA template"))
        for table in TABLES:
            await conn.execute(text(f'CREATE TABLE template."{table}" AS SELECT * FROM public."{table}"'))


async def restore_pg_template() -> None:
    async with engine.begin() as conn:
        quoted = ", ".join(f'public."{t}"' for t in TABLES)
        await conn.execute(text(f"TRUNCATE {quoted} RESTART IDENTITY CASCADE"))
        for table in TABLES:
            await conn.execute(text(f'INSERT INTO public."{table}" SELECT * FROM template."{table}"'))
            await conn.execute(
                text(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), COALESCE(MAX(id), 0) + 1, false) "
                    f'FROM public."{table}"'
                )
            )


@pytest.fixture(scope="session")
def seeded_template():
    asyncio.run(create_and_seed())
    if IS_SQLITE:
        shutil.copy(SQLITE_FILE, SQLITE_TEMPLATE)
        yield
        SQLITE_TEMPLATE.unlink(missing_ok=True)
    else:
        asyncio.run(save_pg_template())
        yield


@pytest.fixture
def client(seeded_template):
    if IS_SQLITE:
        shutil.copy(SQLITE_TEMPLATE, SQLITE_FILE)
    else:
        asyncio.run(restore_pg_template())
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def run_db():
    """Run `await fn(db)` with a fresh session, for tests that call services directly."""

    def run(fn):
        async def runner():
            async with SessionLocal() as db:
                return await fn(db)

        return asyncio.run(runner())

    return run


@pytest.fixture
def advance(run_db):
    """Move the simulated fleet forward by `ticks` health-check rounds."""

    def move(ticks: int) -> int:
        async def go(db):
            state = await clock.get_state(db)
            return await clock.advance_fleet(db, state.clock + ticks * clock.tick_length() + timedelta(milliseconds=1))

        return run_db(go)

    return move


def login(client: TestClient, email: str, password: str = DEMO_PASSWORD) -> dict[str, str]:
    response = client.post("/api/auth/login", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def admin(client):
    return login(client, "admin@fleet.demo")


@pytest.fixture
def operator(client):
    return login(client, "operator@fleet.demo")


@pytest.fixture
def viewer(client):
    return login(client, "viewer@fleet.demo")
