"""QC Fleet Ops API: monitoring, staged updates and backups for a simulated fleet of quantum computer racks."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.db import Base, SessionLocal, engine
from app.routers import alerts, auth, backups, fleet, status, updates
from app.seed import seed_demo

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.auto_create_tables:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    if settings.seed_demo_data:
        async with SessionLocal() as db:
            await seed_demo(db)  # no-op when the database already has data
    yield
    await engine.dispose()


app = FastAPI(
    title="QC Fleet Ops API",
    version="1.0.0",
    description=(
        "Monitoring, alerting, staged updates and backups for a simulated fleet of trapped-ion quantum computer "
        "racks (control PCs, FPGA controllers, switches, PDUs). Demo logins use the password `demo1234`."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (auth.router, fleet.router, alerts.router, updates.router, backups.router, status.router):
    app.include_router(router)


@app.get("/health", tags=["public"])
async def health() -> dict[str, str]:
    """Liveness check for the hosting platform and the dashboard's "API online" badge (no database call)."""
    return {"status": "ok"}
