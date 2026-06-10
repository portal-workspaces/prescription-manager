"""Tests for the prescription management API.

Uses httpx AsyncClient against the real FastAPI app with an in-memory
SQLite database to avoid touching any persistent state.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from prescription_manager.db.database import Base, get_session
from prescription_manager.main import app

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_engine = create_async_engine("sqlite+aiosqlite://", echo=False)
_TestSession = async_sessionmaker(_engine, class_=AsyncSession, expire_on_commit=False)


@pytest_asyncio.fixture(autouse=True)
async def _setup_db() -> AsyncGenerator[None, None]:
    """Create tables before and drop after each test."""
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def _override_session() -> AsyncGenerator[AsyncSession, None]:
    async with _TestSession() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    app.dependency_overrides[get_session] = _override_session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_BASE_RX = {
    "patient_id": "PAT-001",
    "prescriber_id": "DR-100",
    "medication_ndc": "00056-0170-70",
    "medication_name": "Warfarin Sodium 5mg",
    "dosage": "5mg",
    "frequency": "once daily",
    "route": "oral",
    "quantity": 30,
    "refills_authorized": 3,
    "start_date": str(date.today()),
    "dea_schedule": "unscheduled",
}


async def _create_rx(
    client: AsyncClient,
    overrides: dict | None = None,
) -> dict:
    payload = {**_BASE_RX, **(overrides or {})}
    resp = await client.post("/prescriptions", json=payload)
    assert resp.status_code == 201
    return resp.json()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_prescription(client: AsyncClient) -> None:
    data = await _create_rx(client)
    assert data["patient_id"] == "PAT-001"
    assert data["medication_name"] == "Warfarin Sodium 5mg"
    assert data["status"] == "active"
    assert data["refills_remaining"] == 3
    assert data["refills_authorized"] == 3


@pytest.mark.asyncio
async def test_get_prescription(client: AsyncClient) -> None:
    created = await _create_rx(client)
    resp = await client.get(f"/prescriptions/{created['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


@pytest.mark.asyncio
async def test_get_prescription_not_found(client: AsyncClient) -> None:
    resp = await client.get("/prescriptions/99999")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_patient_prescriptions(client: AsyncClient) -> None:
    await _create_rx(client)
    await _create_rx(client, {"medication_ndc": "00378-0234-01", "medication_name": "Metformin 500mg"})
    resp = await client.get("/patients/PAT-001/prescriptions")
    assert resp.status_code == 200
    assert len(resp.json()) == 2


@pytest.mark.asyncio
async def test_update_prescription(client: AsyncClient) -> None:
    created = await _create_rx(client)
    resp = await client.put(
        f"/prescriptions/{created['id']}",
        json={"dosage": "10mg", "notes": "Increased dosage per follow-up"},
    )
    assert resp.status_code == 200
    assert resp.json()["dosage"] == "10mg"
    assert resp.json()["notes"] == "Increased dosage per follow-up"


@pytest.mark.asyncio
async def test_cancel_prescription(client: AsyncClient) -> None:
    created = await _create_rx(client)
    resp = await client.put(f"/prescriptions/{created['id']}/cancel")
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_cancel_already_cancelled(client: AsyncClient) -> None:
    created = await _create_rx(client)
    await client.put(f"/prescriptions/{created['id']}/cancel")
    resp = await client.put(f"/prescriptions/{created['id']}/cancel")
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_refill_prescription(client: AsyncClient) -> None:
    created = await _create_rx(client)
    resp = await client.post(
        f"/prescriptions/{created['id']}/refill",
        json={"pharmacy_id": "PHARM-01", "pharmacist_id": "RPH-50"},
    )
    assert resp.status_code == 201
    refill = resp.json()
    assert refill["quantity_dispensed"] == 30
    assert refill["pharmacy_id"] == "PHARM-01"

    # Verify remaining count decremented
    rx = (await client.get(f"/prescriptions/{created['id']}")).json()
    assert rx["refills_remaining"] == 2


@pytest.mark.asyncio
async def test_refill_exhausted(client: AsyncClient) -> None:
    created = await _create_rx(client, {"refills_authorized": 1})

    # First refill succeeds
    resp = await client.post(
        f"/prescriptions/{created['id']}/refill",
        json={"pharmacy_id": "PHARM-01"},
    )
    assert resp.status_code == 201

    # Prescription should now be "filled"
    rx = (await client.get(f"/prescriptions/{created['id']}")).json()
    assert rx["status"] == "filled"
    assert rx["refills_remaining"] == 0

    # Second refill attempt fails
    resp = await client.post(
        f"/prescriptions/{created['id']}/refill",
        json={"pharmacy_id": "PHARM-01"},
    )
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_refill_expired_prescription(client: AsyncClient) -> None:
    yesterday = str(date.today() - timedelta(days=1))
    created = await _create_rx(client, {
        "refills_authorized": 3,
        "end_date": yesterday,
    })
    resp = await client.post(
        f"/prescriptions/{created['id']}/refill",
        json={"pharmacy_id": "PHARM-01"},
    )
    assert resp.status_code == 409
    assert "expired" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_interaction_check_detects_warfarin_aspirin(client: AsyncClient) -> None:
    resp = await client.post(
        "/prescriptions/interaction-check",
        json={
            "medication_ndcs": ["00056-0170-70", "00113-0274-71"],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["interactions_found"] == 1
    assert body["has_severe"] is True
    assert "warfarin" in body["interactions"][0]["description"].lower()


@pytest.mark.asyncio
async def test_interaction_check_contraindicated_ssri_maoi(client: AsyncClient) -> None:
    resp = await client.post(
        "/prescriptions/interaction-check",
        json={
            "medication_ndcs": ["00777-3105-02", "00071-0350-24"],
        },
    )
    body = resp.json()
    assert body["has_contraindicated"] is True
    assert body["interactions"][0]["severity"] == "contraindicated"


@pytest.mark.asyncio
async def test_interaction_check_no_interactions(client: AsyncClient) -> None:
    resp = await client.post(
        "/prescriptions/interaction-check",
        json={
            "medication_ndcs": ["00056-0170-70", "00378-0234-01"],
        },
    )
    body = resp.json()
    assert body["interactions_found"] == 0
    assert body["has_severe"] is False


@pytest.mark.asyncio
async def test_controlled_substance_schedule_ii_no_refills(client: AsyncClient) -> None:
    """Schedule II substances cannot have any refills."""
    resp = await client.post(
        "/prescriptions",
        json={
            **_BASE_RX,
            "medication_ndc": "00591-0405-01",
            "medication_name": "Oxycodone 5mg",
            "dea_schedule": "schedule_ii",
            "refills_authorized": 1,
        },
    )
    assert resp.status_code == 422
    assert "schedule_ii" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_controlled_substance_schedule_ii_zero_refills_ok(
    client: AsyncClient,
) -> None:
    """Schedule II with 0 refills should succeed."""
    resp = await client.post(
        "/prescriptions",
        json={
            **_BASE_RX,
            "medication_ndc": "00591-0405-01",
            "medication_name": "Oxycodone 5mg",
            "dea_schedule": "schedule_ii",
            "refills_authorized": 0,
        },
    )
    assert resp.status_code == 201
    assert resp.json()["dea_schedule"] == "schedule_ii"


@pytest.mark.asyncio
async def test_controlled_substance_schedule_iii_max_five(client: AsyncClient) -> None:
    """Schedule III caps at 5 refills."""
    resp = await client.post(
        "/prescriptions",
        json={
            **_BASE_RX,
            "medication_ndc": "00228-2001-11",
            "medication_name": "Testosterone Cypionate 200mg/mL",
            "dea_schedule": "schedule_iii",
            "refills_authorized": 6,
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_blocks_contraindicated_interaction(client: AsyncClient) -> None:
    """Creating an Rx that would contraindicate with an existing active Rx should fail."""
    # First, create an SSRI prescription for the patient
    await _create_rx(client, {
        "medication_ndc": "00777-3105-02",
        "medication_name": "Fluoxetine 20mg",
    })

    # Now try to prescribe an MAOI for the same patient
    resp = await client.post(
        "/prescriptions",
        json={
            **_BASE_RX,
            "medication_ndc": "00071-0350-24",
            "medication_name": "Phenelzine 15mg",
        },
    )
    assert resp.status_code == 409
    assert "contraindicated" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_cannot_modify_cancelled_prescription(client: AsyncClient) -> None:
    created = await _create_rx(client)
    await client.put(f"/prescriptions/{created['id']}/cancel")
    resp = await client.put(
        f"/prescriptions/{created['id']}",
        json={"dosage": "10mg"},
    )
    assert resp.status_code == 409
