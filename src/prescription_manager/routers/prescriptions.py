"""HTTP endpoints for prescription management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from prescription_manager.db.database import get_session
from prescription_manager.schemas.prescription import (
    DrugInteractionCheck,
    InteractionCheckResponse,
    InteractionDetail,
    PrescriptionCreate,
    PrescriptionResponse,
    PrescriptionUpdate,
    RefillRequest,
    RefillResponse,
)
from prescription_manager.services import prescription_service

router = APIRouter()


# ---------------------------------------------------------------------------
# Prescriptions
# ---------------------------------------------------------------------------


@router.post(
    "/prescriptions",
    response_model=PrescriptionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new prescription",
)
async def create_prescription(
    payload: PrescriptionCreate,
    session: AsyncSession = Depends(get_session),
) -> PrescriptionResponse:
    """Issue a new prescription.

    Validates DEA schedule refill limits and checks for contraindicated
    interactions with the patient's existing active medications.
    """
    rx = await prescription_service.create_prescription(session, payload)
    return PrescriptionResponse.model_validate(rx)


@router.get(
    "/prescriptions/{prescription_id}",
    response_model=PrescriptionResponse,
    summary="Get a prescription by ID",
)
async def get_prescription(
    prescription_id: int,
    session: AsyncSession = Depends(get_session),
) -> PrescriptionResponse:
    """Retrieve a single prescription, including its refill history."""
    rx = await prescription_service.get_prescription(session, prescription_id)
    return PrescriptionResponse.model_validate(rx)


@router.get(
    "/patients/{patient_id}/prescriptions",
    response_model=list[PrescriptionResponse],
    summary="List prescriptions for a patient",
)
async def get_patient_prescriptions(
    patient_id: str,
    active_only: bool = Query(False, description="Return only active prescriptions"),
    session: AsyncSession = Depends(get_session),
) -> list[PrescriptionResponse]:
    """Return all prescriptions belonging to the specified patient."""
    rxs = await prescription_service.get_patient_prescriptions(
        session, patient_id, active_only=active_only
    )
    return [PrescriptionResponse.model_validate(rx) for rx in rxs]


@router.put(
    "/prescriptions/{prescription_id}",
    response_model=PrescriptionResponse,
    summary="Update a prescription",
)
async def update_prescription(
    prescription_id: int,
    payload: PrescriptionUpdate,
    session: AsyncSession = Depends(get_session),
) -> PrescriptionResponse:
    """Apply a partial update to an existing prescription.

    Cannot modify cancelled prescriptions. Refill count changes are
    re-validated against DEA schedule rules.
    """
    rx = await prescription_service.update_prescription(session, prescription_id, payload)
    return PrescriptionResponse.model_validate(rx)


@router.put(
    "/prescriptions/{prescription_id}/cancel",
    response_model=PrescriptionResponse,
    summary="Cancel a prescription",
)
async def cancel_prescription(
    prescription_id: int,
    session: AsyncSession = Depends(get_session),
) -> PrescriptionResponse:
    """Cancel an active or on-hold prescription."""
    rx = await prescription_service.cancel_prescription(session, prescription_id)
    return PrescriptionResponse.model_validate(rx)


# ---------------------------------------------------------------------------
# Refills
# ---------------------------------------------------------------------------


@router.post(
    "/prescriptions/{prescription_id}/refill",
    response_model=RefillResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Refill a prescription",
)
async def refill_prescription(
    prescription_id: int,
    payload: RefillRequest,
    session: AsyncSession = Depends(get_session),
) -> RefillResponse:
    """Process a refill.

    Validates that the prescription is active, not expired, and has
    remaining refills. Marks the Rx as *filled* if this was the last
    authorized refill.
    """
    refill = await prescription_service.process_refill(session, prescription_id, payload)
    return RefillResponse.model_validate(refill)


# ---------------------------------------------------------------------------
# Interaction checking
# ---------------------------------------------------------------------------


@router.post(
    "/prescriptions/interaction-check",
    response_model=InteractionCheckResponse,
    summary="Check drug-drug interactions",
)
async def interaction_check(
    payload: DrugInteractionCheck,
    session: AsyncSession = Depends(get_session),
) -> InteractionCheckResponse:
    """Cross-reference two or more NDC codes for known drug-drug interactions.

    Optionally include a *patient_id* to automatically include that
    patient's current active medications in the check.
    """
    interactions = await prescription_service.check_drug_interactions(
        session,
        payload.medication_ndcs,
        patient_id=payload.patient_id,
    )
    details = [
        InteractionDetail(
            drug_a_name=ix.drug_a_name,
            drug_a_ndc=ix.drug_a_ndc,
            drug_b_name=ix.drug_b_name,
            drug_b_ndc=ix.drug_b_ndc,
            severity=ix.severity,
            description=ix.description,
            clinical_effects=ix.clinical_effects,
            management=ix.management,
        )
        for ix in interactions
    ]
    return InteractionCheckResponse(
        interactions_found=len(details),
        has_severe=any(d.severity == "severe" for d in details),
        has_contraindicated=any(d.severity == "contraindicated" for d in details),
        interactions=details,
    )
