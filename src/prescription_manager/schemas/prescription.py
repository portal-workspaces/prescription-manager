"""Pydantic v2 request/response schemas for the prescription API."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Prescription
# ---------------------------------------------------------------------------

class PrescriptionCreate(BaseModel):
    """Payload for creating a new prescription."""

    patient_id: str = Field(..., min_length=1, max_length=64)
    prescriber_id: str = Field(..., min_length=1, max_length=64)
    medication_ndc: str = Field(..., pattern=r"^\d{5}-\d{4}-\d{2}$", description="NDC in 5-4-2 format")
    medication_name: str = Field(..., min_length=1, max_length=255)
    dosage: str = Field(..., min_length=1, max_length=100, examples=["10mg"])
    frequency: str = Field(..., min_length=1, max_length=100, examples=["twice daily"])
    route: str = Field(..., min_length=1, max_length=50, examples=["oral"])
    quantity: int = Field(..., gt=0)
    refills_authorized: int = Field(0, ge=0, le=99)
    start_date: date
    end_date: date | None = None
    pharmacy_id: str | None = Field(None, max_length=64)
    dea_schedule: Literal[
        "unscheduled",
        "schedule_ii",
        "schedule_iii",
        "schedule_iv",
        "schedule_v",
    ] = "unscheduled"
    notes: str | None = None


class PrescriptionUpdate(BaseModel):
    """Payload for updating an existing prescription (partial update)."""

    dosage: str | None = Field(None, min_length=1, max_length=100)
    frequency: str | None = Field(None, min_length=1, max_length=100)
    route: str | None = Field(None, min_length=1, max_length=50)
    quantity: int | None = Field(None, gt=0)
    refills_authorized: int | None = Field(None, ge=0, le=99)
    end_date: date | None = None
    pharmacy_id: str | None = Field(None, max_length=64)
    status: Literal[
        "active", "filled", "expired", "cancelled", "on_hold"
    ] | None = None
    notes: str | None = None


class RefillResponse(BaseModel):
    """Read representation of a single refill event."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    prescription_id: int
    pharmacy_id: str
    quantity_dispensed: int
    dispensed_at: datetime
    pharmacist_id: str | None = None
    copay_amount: float | None = None
    notes: str | None = None


class PrescriptionResponse(BaseModel):
    """Read representation of a prescription."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    patient_id: str
    prescriber_id: str
    medication_ndc: str
    medication_name: str
    dosage: str
    frequency: str
    route: str
    quantity: int
    refills_remaining: int
    refills_authorized: int
    start_date: date
    end_date: date | None = None
    status: str
    pharmacy_id: str | None = None
    dea_schedule: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
    refills: list[RefillResponse] = []


# ---------------------------------------------------------------------------
# Refill request
# ---------------------------------------------------------------------------

class RefillRequest(BaseModel):
    """Request body when a patient or pharmacy requests a refill."""

    pharmacy_id: str = Field(..., min_length=1, max_length=64)
    quantity_dispensed: int | None = Field(None, gt=0, description="Defaults to Rx quantity if omitted")
    pharmacist_id: str | None = Field(None, max_length=64)
    copay_amount: float | None = Field(None, ge=0)
    notes: str | None = None


# ---------------------------------------------------------------------------
# Drug interaction check
# ---------------------------------------------------------------------------

class DrugInteractionCheck(BaseModel):
    """Input for a drug-drug interaction check."""

    medication_ndcs: list[str] = Field(
        ...,
        min_length=2,
        description="Two or more NDC codes to cross-check for interactions",
    )
    patient_id: str | None = Field(
        None,
        max_length=64,
        description="Optional patient ID to also include their active medications",
    )


class InteractionDetail(BaseModel):
    """Single interaction found between two drugs."""

    drug_a_name: str
    drug_a_ndc: str
    drug_b_name: str
    drug_b_ndc: str
    severity: str
    description: str
    clinical_effects: str | None = None
    management: str | None = None


class InteractionCheckResponse(BaseModel):
    """Result of a drug interaction check."""

    interactions_found: int
    has_severe: bool
    has_contraindicated: bool
    interactions: list[InteractionDetail]
