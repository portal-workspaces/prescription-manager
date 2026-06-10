"""Drug-drug interaction checking service.

Contains a curated lookup table of clinically significant interactions and
utilities to cross-check an arbitrary set of NDC codes.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True, slots=True)
class Interaction:
    """A known interaction between two medications."""

    drug_a_ndc: str
    drug_a_name: str
    drug_b_ndc: str
    drug_b_name: str
    severity: str  # minor | moderate | severe | contraindicated
    description: str
    clinical_effects: str | None = None
    management: str | None = None


# ---------------------------------------------------------------------------
# Sample interaction database
# NDCs are illustrative; real-world systems would query a service like
# First Databank or Medi-Span.
# ---------------------------------------------------------------------------

_INTERACTION_TABLE: list[Interaction] = [
    # Warfarin + Aspirin
    Interaction(
        drug_a_ndc="00056-0170-70",
        drug_a_name="Warfarin Sodium 5mg",
        drug_b_ndc="00113-0274-71",
        drug_b_name="Aspirin 325mg",
        severity="severe",
        description="Concurrent use of warfarin and aspirin increases bleeding risk significantly.",
        clinical_effects="Elevated INR, increased risk of GI hemorrhage, bruising, and intracranial bleeding.",
        management="Avoid combination unless specifically indicated. Monitor INR closely if co-prescribed.",
    ),
    # SSRI (Fluoxetine) + MAOI (Phenelzine)
    Interaction(
        drug_a_ndc="00777-3105-02",
        drug_a_name="Fluoxetine 20mg",
        drug_b_ndc="00071-0350-24",
        drug_b_name="Phenelzine 15mg",
        severity="contraindicated",
        description="SSRIs and MAOIs must not be used together due to risk of serotonin syndrome.",
        clinical_effects="Hyperthermia, rigidity, myoclonus, autonomic instability, mental status changes, coma.",
        management="Allow at least 14-day washout between MAOI and SSRI (5 weeks for fluoxetine).",
    ),
    # Metformin + Iodinated contrast
    Interaction(
        drug_a_ndc="00378-0234-01",
        drug_a_name="Metformin 500mg",
        drug_b_ndc="00270-1518-25",
        drug_b_name="Iohexol (Omnipaque)",
        severity="moderate",
        description="Iodinated contrast can cause acute kidney injury, raising metformin-associated lactic acidosis risk.",
        clinical_effects="Lactic acidosis in patients with renal impairment receiving metformin and contrast.",
        management="Withhold metformin on day of and 48h after contrast; check renal function before resuming.",
    ),
    # Simvastatin + Amiodarone
    Interaction(
        drug_a_ndc="00006-0726-61",
        drug_a_name="Simvastatin 40mg",
        drug_b_ndc="00008-4158-01",
        drug_b_name="Amiodarone 200mg",
        severity="severe",
        description="Amiodarone inhibits CYP3A4, significantly increasing simvastatin levels and myopathy risk.",
        clinical_effects="Rhabdomyolysis, myalgia, elevated CK, acute renal failure.",
        management="Do not exceed simvastatin 20mg/day when combined with amiodarone.",
    ),
    # Ciprofloxacin + Tizanidine
    Interaction(
        drug_a_ndc="00093-0871-01",
        drug_a_name="Ciprofloxacin 500mg",
        drug_b_ndc="00591-5503-01",
        drug_b_name="Tizanidine 4mg",
        severity="contraindicated",
        description="Ciprofloxacin is a potent CYP1A2 inhibitor and dramatically increases tizanidine exposure.",
        clinical_effects="Severe hypotension, excessive sedation, bradycardia.",
        management="Co-administration is contraindicated. Choose an alternative muscle relaxant or antibiotic.",
    ),
    # Lisinopril + Potassium supplements
    Interaction(
        drug_a_ndc="00093-1040-01",
        drug_a_name="Lisinopril 10mg",
        drug_b_ndc="00245-0130-01",
        drug_b_name="Potassium Chloride 20mEq",
        severity="moderate",
        description="ACE inhibitors reduce aldosterone, decreasing potassium excretion. Supplemental potassium adds risk.",
        clinical_effects="Hyperkalemia leading to cardiac arrhythmias, muscle weakness, or cardiac arrest.",
        management="Monitor serum potassium regularly. Avoid routine supplementation unless hypokalemia documented.",
    ),
    # Clopidogrel + Omeprazole
    Interaction(
        drug_a_ndc="63653-1135-01",
        drug_a_name="Clopidogrel 75mg",
        drug_b_ndc="00186-5020-31",
        drug_b_name="Omeprazole 20mg",
        severity="moderate",
        description="Omeprazole inhibits CYP2C19, reducing conversion of clopidogrel to its active metabolite.",
        clinical_effects="Diminished antiplatelet effect, increased risk of cardiovascular events.",
        management="Consider pantoprazole as an alternative PPI; it has less CYP2C19 inhibition.",
    ),
    # Digoxin + Verapamil
    Interaction(
        drug_a_ndc="00173-0249-55",
        drug_a_name="Digoxin 0.25mg",
        drug_b_ndc="00025-1921-31",
        drug_b_name="Verapamil 120mg",
        severity="severe",
        description="Verapamil raises digoxin serum levels by 50-75% via P-glycoprotein inhibition.",
        clinical_effects="Digoxin toxicity: nausea, visual disturbances, bradycardia, arrhythmias.",
        management="Reduce digoxin dose by 33-50% when starting verapamil. Monitor digoxin levels.",
    ),
    # Methotrexate + NSAIDs (Ibuprofen)
    Interaction(
        drug_a_ndc="00555-0572-02",
        drug_a_name="Methotrexate 2.5mg",
        drug_b_ndc="00113-0604-71",
        drug_b_name="Ibuprofen 200mg",
        severity="severe",
        description="NSAIDs reduce renal clearance of methotrexate, increasing toxicity risk.",
        clinical_effects="Bone marrow suppression, mucositis, hepatotoxicity, nephrotoxicity.",
        management="Avoid NSAIDs with high-dose methotrexate. Use with extreme caution at low doses.",
    ),
    # Lithium + Hydrochlorothiazide
    Interaction(
        drug_a_ndc="00054-0019-25",
        drug_a_name="Lithium Carbonate 300mg",
        drug_b_ndc="00603-3856-21",
        drug_b_name="Hydrochlorothiazide 25mg",
        severity="severe",
        description="Thiazide diuretics reduce lithium renal clearance by 25%, raising serum levels.",
        clinical_effects="Lithium toxicity: tremor, ataxia, confusion, seizures, renal impairment.",
        management="Reduce lithium dose by 25-50% when adding a thiazide. Monitor lithium levels weekly initially.",
    ),
]

# Build an index keyed on (ndc_a, ndc_b) with both orderings for O(1) lookup.
_INDEX: dict[tuple[str, str], Interaction] = {}
for _ix in _INTERACTION_TABLE:
    _INDEX[(_ix.drug_a_ndc, _ix.drug_b_ndc)] = _ix
    _INDEX[(_ix.drug_b_ndc, _ix.drug_a_ndc)] = _ix


def check_interactions(ndc_codes: list[str]) -> list[Interaction]:
    """Return all known interactions among the given NDC codes.

    Every unique pair of NDCs is checked against the lookup table.
    """
    found: list[Interaction] = []
    seen: set[tuple[str, str]] = set()

    for a, b in combinations(ndc_codes, 2):
        key = tuple(sorted((a, b)))
        if key in seen:
            continue
        seen.add(key)  # type: ignore[arg-type]

        interaction = _INDEX.get((a, b))
        if interaction is not None:
            found.append(interaction)

    return found


def get_all_known_interactions() -> list[Interaction]:
    """Return the full curated interaction list (useful for admin/export)."""
    return list(_INTERACTION_TABLE)
