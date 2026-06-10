# MedVault Prescription Manager

Medication prescribing and pharmacy fulfillment tracking service built with Python and FastAPI.

## Features

- **E-Prescribing** - Create, update, and manage medication prescriptions with full lifecycle tracking (active, filled, expired, cancelled, on-hold).
- **Drug Interaction Checking** - Cross-reference medications against a curated database of clinically significant drug-drug interactions with severity levels (minor, moderate, severe, contraindicated).
- **DEA Schedule Compliance** - Automatic enforcement of controlled substance refill limits per 21 CFR 1306 (e.g., Schedule II: no refills; Schedule III-V: max 5 refills in 6 months).
- **Refill Management** - Track refill events with pharmacy, pharmacist, and copay details. Automatic status transitions when refills are exhausted.
- **Patient Medication History** - Query all prescriptions for a patient with optional active-only filtering.

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/prescriptions` | Create a new prescription |
| `GET` | `/prescriptions/{id}` | Get prescription by ID |
| `GET` | `/patients/{patient_id}/prescriptions` | List patient prescriptions |
| `PUT` | `/prescriptions/{id}` | Update a prescription |
| `PUT` | `/prescriptions/{id}/cancel` | Cancel a prescription |
| `POST` | `/prescriptions/{id}/refill` | Process a refill |
| `POST` | `/prescriptions/interaction-check` | Check drug-drug interactions |
| `GET` | `/health` | Service health check |

## Quick Start

```bash
# Install dependencies
pip install -e ".[dev]"

# Run the server
PYTHONPATH=src uvicorn prescription_manager.main:app --reload

# Run tests
PYTHONPATH=src pytest
```

## Docker

```bash
docker build -t prescription-manager .
docker run -p 8000:8000 prescription-manager
```

## Tech Stack

- **FastAPI** - Async web framework with OpenAPI docs
- **SQLAlchemy 2.0** - Async ORM with mapped columns
- **Pydantic v2** - Request/response validation
- **Alembic** - Database migrations
- **aiosqlite** - Async SQLite driver (swap for asyncpg in production)

## Drug Interaction Database

The built-in interaction checker includes sample entries for common clinically significant interactions:

- Warfarin + Aspirin (severe)
- SSRIs + MAOIs (contraindicated)
- Metformin + Iodinated contrast (moderate)
- Simvastatin + Amiodarone (severe)
- Ciprofloxacin + Tizanidine (contraindicated)
- And more

In production, integrate with a commercial drug database (First Databank, Medi-Span) for comprehensive coverage.
