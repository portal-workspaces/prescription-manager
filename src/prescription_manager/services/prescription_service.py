"""Core business-logic layer for prescription management.

All database interaction goes through this module so that routers
stay thin and testable.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Sequence

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from prescription_manager.models.prescription import (
    DEASchedule,
    Prescription,
    PrescriptionStatus,
    Refill,
)
from prescription_manager.schemas.prescription import (
    PrescriptionCreate,
    PrescriptionUpdate,
    RefillRequest,
)
from prescription_manager.services.interaction_checker import (
    Interaction,
    check_interactions,
)

# ---------------------------------------------------------------------------
# DEA schedule refill rules (21 CFR 1306)
# ---------------------------------------------------------------------------
_MAX_REFILLS_BY_SCHEDULE: dict[DEASchedule, int] = {
    DEASchedule.UNSCHEDULED: 99,       # No federal cap
    DEASchedule.SCHEDULE_II: 0,        # No refills allowed
    DEASchedule.SCHEDULE_III: 5,       # Up to 5 refills in 6 months
    DEASchedule.SCHEDULE_IV: 5,
    DEASchedule.SCHEDULE_V: 5,
}


def _validate_dea_refills(schedule: DEASchedule, requested_refills: int) -> None:
    """Raise if the requested refill count violates DEA schedule rules."""
    max_allowed = _MAX_REFILLS_BY_SCHEDULE.get(schedule, 0)
    if requested_refills > max_allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=(
                f"DEA schedule {schedule.value} permits a maximum of "
                f"{max_allowed} refill(s); {requested_refills} were requested."
            ),
        )


# ---------------------------------------------------------------------------
# CRUD + business rules
# ---------------------------------------------------------------------------

async def create_prescription(
    session: AsyncSession,
    payload: PrescriptionCreate,
) -> Prescription:
    """Create a new prescription after DEA validation and interaction check."""
    dea_schedule = DEASchedule(payload.dea_schedule)
    _validate_dea_refills(dea_schedule, payload.refills_authorized)

    # Check interactions against the patient's other active medications
    active_ndcs = await _get_patient_active_ndcs(session, payload.patient_id)
    if active_ndcs:
        all_ndcs = [payload.medication_ndc, *active_ndcs]
        interactions = check_interactions(all_ndcs)
        contraindicated = [i for i in interactions if i.severity == "contraindicated"]
        if contraindicated:
            descriptions = "; ".join(i.description for i in contraindicated)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Contraindicated interaction(s) detected: {descriptions}",
            )

    rx = Prescription(
        patient_id=payload.patient_id,
        prescriber_id=payload.prescriber_id,
        medication_ndc=payload.medication_ndc,
        medication_name=payload.medication_name,
        dosage=payload.dosage,
        frequency=payload.frequency,
        route=payload.route,
        quantity=payload.quantity,
        refills_remaining=payload.refills_authorized,
        refills_authorized=payload.refills_authorized,
        start_date=payload.start_date,
        end_date=payload.end_date,
        pharmacy_id=payload.pharmacy_id,
        dea_schedule=dea_schedule,
        notes=payload.notes,
    )
    session.add(rx)
    await session.flush()
    await session.refresh(rx, attribute_names=["refills"])
    return rx


async def get_prescription(session: AsyncSession, rx_id: int) -> Prescription:
    """Fetch a single prescription by ID, raising 404 if absent."""
    stmt = (
        select(Prescription)
        .options(selectinload(Prescription.refills))
        .where(Prescription.id == rx_id)
    )
    result = await session.execute(stmt)
    rx = result.scalar_one_or_none()
    if rx is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Prescription {rx_id} not found.",
        )
    return rx


async def get_patient_prescriptions(
    session: AsyncSession,
    patient_id: str,
    *,
    active_only: bool = False,
) -> Sequence[Prescription]:
    """Return all prescriptions for a patient, optionally filtered to active."""
    stmt = (
        select(Prescription)
        .options(selectinload(Prescription.refills))
        .where(Prescription.patient_id == patient_id)
        .order_by(Prescription.created_at.desc())
    )
    if active_only:
        stmt = stmt.where(Prescription.status == PrescriptionStatus.ACTIVE)
    result = await session.execute(stmt)
    return result.scalars().all()


async def update_prescription(
    session: AsyncSession,
    rx_id: int,
    payload: PrescriptionUpdate,
) -> Prescription:
    """Apply a partial update to a prescription."""
    rx = await get_prescription(session, rx_id)

    if rx.status == PrescriptionStatus.CANCELLED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot modify a cancelled prescription.",
        )

    update_data = payload.model_dump(exclude_unset=True)

    # If updating refills_authorized, re-validate DEA schedule
    if "refills_authorized" in update_data:
        _validate_dea_refills(rx.dea_schedule, update_data["refills_authorized"])
        delta = update_data["refills_authorized"] - rx.refills_authorized
        rx.refills_remaining = max(rx.refills_remaining + delta, 0)

    if "status" in update_data:
        update_data["status"] = PrescriptionStatus(update_data["status"])

    for field, value in update_data.items():
        setattr(rx, field, value)

    rx.updated_at = datetime.utcnow()
    await session.flush()
    await session.refresh(rx, attribute_names=["refills"])
    return rx


async def cancel_prescription(session: AsyncSession, rx_id: int) -> Prescription:
    """Cancel an active or on-hold prescription."""
    rx = await get_prescription(session, rx_id)
    if rx.status in (PrescriptionStatus.CANCELLED, PrescriptionStatus.EXPIRED):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Prescription is already {rx.status.value}.",
        )
    rx.status = PrescriptionStatus.CANCELLED
    rx.updated_at = datetime.utcnow()
    await session.flush()
    await session.refresh(rx, attribute_names=["refills"])
    return rx


async def process_refill(
    session: AsyncSession,
    rx_id: int,
    payload: RefillRequest,
) -> Refill:
    """Dispense a refill, decrementing the remaining count."""
    rx = await get_prescription(session, rx_id)

    # Business rule checks
    if rx.status != PrescriptionStatus.ACTIVE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot refill a prescription with status '{rx.status.value}'.",
        )
    if rx.end_date and rx.end_date < date.today():
        rx.status = PrescriptionStatus.EXPIRED
        rx.updated_at = datetime.utcnow()
        await session.flush()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Prescription has expired.",
        )
    if rx.refills_remaining <= 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No refills remaining on this prescription.",
        )

    quantity = payload.quantity_dispensed or rx.quantity
    refill = Refill(
        prescription_id=rx.id,
        pharmacy_id=payload.pharmacy_id,
        quantity_dispensed=quantity,
        pharmacist_id=payload.pharmacist_id,
        copay_amount=payload.copay_amount,
        notes=payload.notes,
    )
    rx.refills_remaining -= 1
    rx.updated_at = datetime.utcnow()

    # Mark as filled if this was the last refill
    if rx.refills_remaining == 0:
        rx.status = PrescriptionStatus.FILLED

    session.add(refill)
    await session.flush()
    await session.refresh(refill)
    return refill


async def check_drug_interactions(
    session: AsyncSession,
    ndc_codes: list[str],
    patient_id: str | None = None,
) -> list[Interaction]:
    """Cross-check a set of NDCs (plus active patient meds) for interactions."""
    all_ndcs = list(ndc_codes)
    if patient_id:
        active = await _get_patient_active_ndcs(session, patient_id)
        all_ndcs.extend(active)
    return check_interactions(list(set(all_ndcs)))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def _get_patient_active_ndcs(
    session: AsyncSession,
    patient_id: str,
) -> list[str]:
    """Return NDC codes for all active prescriptions of a given patient."""
    stmt = (
        select(Prescription.medication_ndc)
        .where(Prescription.patient_id == patient_id)
        .where(Prescription.status == PrescriptionStatus.ACTIVE)
    )
    result = await session.execute(stmt)
    return list(result.scalars().all())
