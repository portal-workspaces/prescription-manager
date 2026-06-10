"""SQLAlchemy ORM models for prescriptions, drug interactions, and refills."""

from __future__ import annotations

import enum
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from prescription_manager.db.database import Base


class PrescriptionStatus(str, enum.Enum):
    """Lifecycle states for a prescription."""

    ACTIVE = "active"
    FILLED = "filled"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    ON_HOLD = "on_hold"


class DEASchedule(str, enum.Enum):
    """DEA controlled substance schedules."""

    UNSCHEDULED = "unscheduled"
    SCHEDULE_II = "schedule_ii"
    SCHEDULE_III = "schedule_iii"
    SCHEDULE_IV = "schedule_iv"
    SCHEDULE_V = "schedule_v"


class InteractionSeverity(str, enum.Enum):
    """Severity classification for drug-drug interactions."""

    MINOR = "minor"
    MODERATE = "moderate"
    SEVERE = "severe"
    CONTRAINDICATED = "contraindicated"


class Prescription(Base):
    """A single medication prescription issued by a prescriber."""

    __tablename__ = "prescriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    patient_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    prescriber_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    medication_ndc: Mapped[str] = mapped_column(String(11), nullable=False)
    medication_name: Mapped[str] = mapped_column(String(255), nullable=False)
    dosage: Mapped[str] = mapped_column(String(100), nullable=False)
    frequency: Mapped[str] = mapped_column(String(100), nullable=False)
    route: Mapped[str] = mapped_column(String(50), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    refills_remaining: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    refills_authorized: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[PrescriptionStatus] = mapped_column(
        Enum(PrescriptionStatus),
        nullable=False,
        default=PrescriptionStatus.ACTIVE,
    )
    pharmacy_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dea_schedule: Mapped[DEASchedule] = mapped_column(
        Enum(DEASchedule),
        nullable=False,
        default=DEASchedule.UNSCHEDULED,
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )

    refills: Mapped[list[Refill]] = relationship(
        "Refill", back_populates="prescription", cascade="all, delete-orphan"
    )


class DrugInteraction(Base):
    """Known drug-drug interaction record."""

    __tablename__ = "drug_interactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    drug_a_ndc: Mapped[str] = mapped_column(String(11), nullable=False, index=True)
    drug_a_name: Mapped[str] = mapped_column(String(255), nullable=False)
    drug_b_ndc: Mapped[str] = mapped_column(String(11), nullable=False, index=True)
    drug_b_name: Mapped[str] = mapped_column(String(255), nullable=False)
    severity: Mapped[InteractionSeverity] = mapped_column(
        Enum(InteractionSeverity), nullable=False
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    clinical_effects: Mapped[str | None] = mapped_column(Text, nullable=True)
    management: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_bidirectional: Mapped[bool] = mapped_column(Boolean, default=True)


class Refill(Base):
    """Tracks individual refill events against a prescription."""

    __tablename__ = "refills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prescription_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("prescriptions.id"), nullable=False
    )
    pharmacy_id: Mapped[str] = mapped_column(String(64), nullable=False)
    quantity_dispensed: Mapped[int] = mapped_column(Integer, nullable=False)
    dispensed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    pharmacist_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    copay_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    prescription: Mapped[Prescription] = relationship(
        "Prescription", back_populates="refills"
    )
