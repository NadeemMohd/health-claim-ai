import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "function_app"))
sys.path.insert(0, str(ROOT / "ingestion"))


@pytest.fixture(scope="session")
def rules_table():
    """Rules exactly as they would come back from Azure AI Search (numbers as floats, blanks as None)."""
    rows = []
    with (ROOT / "sample_data" / "health_conditions.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in ("threshold", "threshold_max"):
                r[k] = float(r[k]) if r[k] else None
            for k in ("marker", "unit", "synonyms", "icd10_prefix"):
                r[k] = r[k] or None
            rows.append(r)
    return rows


# Clinical facts as the extraction step should return them for the three sample GP letters.
FACTS = {
    "CUST-1001": {
        "patient_name": "Aisha Khan", "patient_date_of_birth": "1979-04-12",
        "conditions": [{"name": "type 2 diabetes mellitus", "normalized_name": "Type 2 Diabetes Mellitus",
                        "icd10_code": "E11.9", "diagnosis_date": "2025-06", "status": "active",
                        "is_chronic": True, "related_to_claim": True}],
        "observations": [{"marker": "HbA1c", "value": 41, "unit": "mmol/mol", "measured_date": "2026-11-14"},
                         {"marker": "systolic_bp", "value": 128, "unit": "mmHg", "measured_date": None},
                         {"marker": "diastolic_bp", "value": 82, "unit": "mmHg", "measured_date": None},
                         {"marker": "BMI", "value": 27.4, "unit": "kg/m2", "measured_date": None},
                         {"marker": "eGFR", "value": 88, "unit": None, "measured_date": None}],
    },
    "CUST-1002": {
        "patient_name": "James Whitfield", "patient_date_of_birth": "1991-09-03",
        "conditions": [{"name": "medial meniscal tear, right knee", "normalized_name": "Meniscal Tear",
                        "icd10_code": "S83.21", "diagnosis_date": "2026-11-20", "status": "active",
                        "is_chronic": False, "related_to_claim": True},
                       {"name": "mild intermittent asthma", "normalized_name": "Asthma",
                        "icd10_code": "J45.20", "diagnosis_date": None, "status": "active",
                        "is_chronic": True, "related_to_claim": False}],
        "observations": [{"marker": "BMI", "value": 24.1, "unit": "kg/m2", "measured_date": None}],
    },
    "CUST-1003": {
        "patient_name": "Daniel Okafor", "patient_date_of_birth": "1968-02-21",
        "conditions": [{"name": "essential hypertension", "normalized_name": "Essential Hypertension",
                        "icd10_code": "I10", "diagnosis_date": "2024-02", "status": "active",
                        "is_chronic": True, "related_to_claim": True},
                       {"name": "exertional chest tightness", "normalized_name": "Chest Pain",
                        "icd10_code": "R07.4", "diagnosis_date": None, "status": "suspected",
                        "is_chronic": False, "related_to_claim": True}],
        "observations": [{"marker": "systolic_bp", "value": 168, "unit": "mmHg", "measured_date": None},
                         {"marker": "diastolic_bp", "value": 102, "unit": "mmHg", "measured_date": None},
                         {"marker": "total_cholesterol", "value": 6.2, "unit": "mmol/L", "measured_date": None},
                         {"marker": "HbA1c", "value": 39, "unit": "mmol/mol", "measured_date": None},
                         {"marker": "BMI", "value": 31.0, "unit": "kg/m2", "measured_date": None}],
    },
}


@pytest.fixture
def facts():
    import copy
    return copy.deepcopy(FACTS)
