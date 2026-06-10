"""FastAPI application entrypoint for the MedVault Prescription Manager."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from prescription_manager.db.database import engine, Base
from prescription_manager.routers import prescriptions


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Manage application startup and shutdown lifecycle."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


app = FastAPI(
    title="MedVault Prescription Manager",
    description=(
        "Medication prescribing and pharmacy fulfillment tracking service. "
        "Provides e-prescribing workflows, drug interaction checking, "
        "DEA schedule compliance, and refill management."
    ),
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(
    prescriptions.router,
    tags=["prescriptions"],
)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    """Return service health status."""
    return {"status": "healthy", "service": "prescription-manager"}
