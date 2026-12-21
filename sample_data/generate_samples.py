"""
Generate all synthetic sample data for the Health Claim AI PoC.

Creates:
  sample_data/handbooks/*.pdf        - customer handbooks (policy conditions), one per product
  sample_data/gp_letters/*.pdf       - GP letters describing customers' health conditions
  sample_data/claims/*.json          - customer + claim details (the API request body, minus the PDF)
  sample_data/health_conditions.csv  - general health-condition rules (the "database table")

ALL DATA IS FICTITIOUS. Do not replace with real customer or patient data in a PoC environment.

Usage:
    pip install reportlab
    python sample_data/generate_samples.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

ROOT = Path(__file__).resolve().parent
HANDBOOK_DIR = ROOT / "handbooks"
GP_DIR = ROOT / "gp_letters"
CLAIMS_DIR = ROOT / "claims"

styles = getSampleStyleSheet()
H1 = styles["Title"]
H2 = styles["Heading2"]
BODY = ParagraphStyle("body", parent=styles["BodyText"], fontSize=10, leading=14, spaceAfter=6)

# ---------------------------------------------------------------------------
# 1. Customer handbooks (policy conditions)
#    Every clause starts with a clause ID (e.g. "HE-4.2") so the ingestion
#    pipeline can chunk per clause and the LLM can cite clauses precisely.
# ---------------------------------------------------------------------------
HANDBOOKS = {
    "HEALTH-ESSENTIAL": {
        "name": "Health Essential",
        "prefix": "HE",
        "sections": [
            ("Section 1: About your cover", [
                ("1.1", "Purpose of cover", "Health Essential provides cover for the diagnosis and treatment of acute conditions that respond quickly to treatment and return you to your previous state of health. It is designed as an entry-level private medical insurance product."),
                ("1.2", "Who is covered", "Cover applies to the policyholder and any dependants named on the policy schedule who are resident in the United Kingdom."),
            ]),
            ("Section 2: Pre-existing conditions", [
                ("2.1", "Moratorium underwriting", "Your policy is underwritten on a moratorium basis. We will not cover any medical condition for which you have had symptoms, medication, diagnostic tests, treatment or advice in the 5 years before your policy start date."),
                ("2.2", "Lifting the moratorium", "A pre-existing condition may become eligible for cover if you complete 2 continuous years of cover after your policy start date without symptoms, medication, diagnostic tests, treatment or advice for that condition."),
            ]),
            ("Section 3: What we cover", [
                ("3.1", "Outpatient consultations", "We cover specialist outpatient consultations up to a maximum of GBP 500 per policy year, provided you have been referred by your GP."),
                ("3.2", "Diagnostic tests", "We cover diagnostic tests, including blood tests, X-rays and MRI scans, when requested by a specialist, within the outpatient limit in clause HE-3.1."),
                ("3.3", "Inpatient and day-patient treatment", "We cover eligible inpatient and day-patient surgery for acute conditions in full at a hospital on our recognised hospital list."),
            ]),
            ("Section 4: What we do not cover", [
                ("4.1", "Chronic conditions", "We do not cover the routine monitoring, management or treatment of chronic conditions. A chronic condition is one that has no known cure, needs ongoing or long-term monitoring, or is likely to recur. Examples include diabetes, hypertension, asthma and chronic kidney disease."),
                ("4.2", "Diabetes", "We do not cover consultations, tests, medication, equipment or education related to the management of diabetes mellitus of any type, including pre-diabetes."),
                ("4.3", "Weight management", "We do not cover treatment for obesity or weight reduction, including bariatric surgery."),
                ("4.4", "Cosmetic treatment", "We do not cover cosmetic or reconstructive treatment unless it is needed following an accident or eligible cancer surgery covered under this policy."),
            ]),
            ("Section 5: Making a claim", [
                ("5.1", "Pre-authorisation", "You must contact us before any treatment begins to confirm cover. Claims for treatment that has not been pre-authorised may be declined."),
                ("5.2", "Medical evidence", "We may ask for a GP referral letter or a specialist report to assess your claim. We will treat all medical information in confidence."),
            ]),
        ],
    },
    "HEALTH-PLUS": {
        "name": "Health Plus",
        "prefix": "HP",
        "sections": [
            ("Section 1: About your cover", [
                ("1.1", "Purpose of cover", "Health Plus provides comprehensive cover for the diagnosis and treatment of acute conditions, with enhanced outpatient and therapy benefits."),
                ("1.2", "Who is covered", "Cover applies to the policyholder and any dependants named on the policy schedule who are resident in the United Kingdom."),
            ]),
            ("Section 2: Pre-existing conditions", [
                ("2.1", "Moratorium underwriting", "We will not cover any medical condition for which you have had symptoms, medication, diagnostic tests, treatment or advice in the 5 years before your policy start date."),
                ("2.2", "Lifting the moratorium", "A pre-existing condition may become eligible after 2 continuous years of cover free of symptoms, medication, tests, treatment or advice for that condition."),
            ]),
            ("Section 3: What we cover", [
                ("3.1", "Outpatient consultations", "We cover specialist outpatient consultations and diagnostic tests up to GBP 1,500 per policy year following GP referral."),
                ("3.2", "Musculoskeletal injuries", "We cover diagnosis and treatment of acute musculoskeletal injuries, including sports injuries, ligament and meniscal tears. Arthroscopic surgery is covered in full when recommended by a consultant orthopaedic surgeon."),
                ("3.3", "Physiotherapy", "We cover up to 10 physiotherapy sessions per policy year following an eligible injury or surgery."),
                ("3.4", "Acute complications of chronic conditions", "Although chronic conditions are excluded, we cover the treatment of an acute flare-up or acute complication of a chronic condition until you are stabilised, for example an acute asthma exacerbation."),
            ]),
            ("Section 4: What we do not cover", [
                ("4.1", "Chronic conditions", "We do not cover routine monitoring or long-term management of chronic conditions, including diabetes, hypertension and chronic kidney disease, except as set out in clause HP-3.4."),
                ("4.2", "Weight management", "We do not cover treatment for obesity, including bariatric surgery, where body mass index (BMI) is the primary reason for treatment."),
                ("4.3", "Cosmetic treatment", "We do not cover cosmetic treatment unless required following an accident covered under this policy."),
            ]),
            ("Section 5: Making a claim", [
                ("5.1", "Pre-authorisation", "Contact us before treatment begins. We will confirm the eligible benefit and any applicable limits."),
                ("5.2", "Medical evidence", "A GP referral letter is required for all outpatient and surgical claims."),
            ]),
        ],
    },
    "HEALTH-PREMIER": {
        "name": "Health Premier",
        "prefix": "HPR",
        "sections": [
            ("Section 1: About your cover", [
                ("1.1", "Purpose of cover", "Health Premier is our most comprehensive cover, including unlimited outpatient benefits and enhanced cancer and cardiac cover."),
            ]),
            ("Section 2: Pre-existing conditions", [
                ("2.1", "Moratorium underwriting", "We will not cover any medical condition for which you have had symptoms, medication, diagnostic tests, treatment or advice in the 5 years before your policy start date."),
                ("2.2", "Lifting the moratorium", "A pre-existing condition may become eligible after 2 continuous years of cover free of symptoms, medication, tests, treatment or advice for that condition."),
                ("2.3", "Related conditions", "Where a new condition is medically related to an excluded pre-existing condition, the new condition is also excluded. For example, cardiac investigations arising from pre-existing hypertension are treated as related."),
            ]),
            ("Section 3: What we cover", [
                ("3.1", "Outpatient consultations", "We cover specialist outpatient consultations and diagnostic tests in full, with no annual limit, following GP referral."),
                ("3.2", "Cardiac cover", "We cover cardiac investigations, including ECG, echocardiogram, exercise tolerance tests and CT coronary angiography, for new symptoms that began after the policy start date."),
                ("3.3", "Diabetes specialist review", "We cover one specialist diabetes review per policy year for diagnosed diabetes, subject to the general health condition rules and the moratorium in clause HPR-2.1."),
                ("3.4", "Cancer cover", "We cover the diagnosis and treatment of cancer in full, including chemotherapy, radiotherapy and biological therapies."),
            ]),
            ("Section 4: What we do not cover", [
                ("4.1", "Chronic condition management", "Apart from clause HPR-3.3, we do not cover routine monitoring or long-term management of chronic conditions."),
                ("4.2", "Cosmetic treatment", "We do not cover cosmetic treatment unless required following an accident or eligible cancer surgery."),
            ]),
            ("Section 5: Making a claim", [
                ("5.1", "Pre-authorisation", "Contact us before treatment begins. Claims involving a possible pre-existing condition will be reviewed by our medical underwriting team."),
            ]),
        ],
    },
}


def build_handbook(product_code: str, spec: dict) -> Path:
    path = HANDBOOK_DIR / f"{product_code.lower()}-customer-handbook.pdf"
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm)
    story = [
        Paragraph(f"{spec['name']} - Customer Handbook", H1),
        Paragraph(f"Product code: {product_code}. Policy terms effective from 1 January 2026. "
                  "This handbook forms part of your policy contract (fictitious sample document).", BODY),
        Spacer(1, 12),
    ]
    for section_title, clauses in spec["sections"]:
        story.append(Paragraph(section_title, H2))
        for num, title, text in clauses:
            clause_id = f"{spec['prefix']}-{num}"
            story.append(Paragraph(f"<b>{clause_id} {title}.</b> {text}", BODY))
    doc.build(story)
    return path


# ---------------------------------------------------------------------------
# 2. Customers, claims and GP letters
# ---------------------------------------------------------------------------
CUSTOMERS = [
    {
        "customer": {
            "customer_id": "CUST-1001",
            "first_name": "Aisha",
            "last_name": "Khan",
            "date_of_birth": "1979-04-12",
            "email": "aisha.khan@example.com",
            "policy_number": "POL-HE-55021",
            "product_code": "HEALTH-ESSENTIAL",
            "policy_start_date": "2024-03-01",
        },
        "claim": {
            "claim_reference": "CLM-2026-0001",
            "claim_type": "OUTPATIENT",
            "treatment_requested": "Specialist endocrinology consultation and HbA1c monitoring",
            "estimated_cost_gbp": 350.00,
            "date_of_service": "2026-12-10",
        },
        "gp_letter": {
            "file": "gp-letter-cust-1001.pdf",
            "practice": "Riverside Medical Centre, Horsham",
            "gp": "Dr Emily Carter",
            "date": "28 November 2026",
            "body": [
                "Re: Mrs Aisha Khan, DOB 12/04/1979",
                "Thank you for seeing Mrs Khan, whom I am referring for a specialist endocrinology opinion.",
                "Mrs Khan was diagnosed with type 2 diabetes mellitus in June 2025. She is managed with metformin 500mg twice daily and lifestyle advice.",
                "Her most recent HbA1c on 14 November 2026 was 41 mmol/mol. Blood pressure 128/82 mmHg. BMI 27.4 kg/m2. Renal function normal (eGFR 88).",
                "She would like a specialist review to discuss whether her medication can be reduced, and ongoing HbA1c monitoring.",
                "Past medical history: nil else of note. No known drug allergies.",
            ],
        },
    },
    {
        "customer": {
            "customer_id": "CUST-1002",
            "first_name": "James",
            "last_name": "Whitfield",
            "date_of_birth": "1991-09-03",
            "email": "james.whitfield@example.com",
            "policy_number": "POL-HP-77310",
            "product_code": "HEALTH-PLUS",
            "policy_start_date": "2023-01-15",
        },
        "claim": {
            "claim_reference": "CLM-2026-0002",
            "claim_type": "DAY_PATIENT_SURGERY",
            "treatment_requested": "Right knee arthroscopy for medial meniscal tear",
            "estimated_cost_gbp": 4200.00,
            "date_of_service": "2027-01-08",
        },
        "gp_letter": {
            "file": "gp-letter-cust-1002.pdf",
            "practice": "Oakwood Surgery, Crawley",
            "gp": "Dr Rahul Mehta",
            "date": "2 December 2026",
            "body": [
                "Re: Mr James Whitfield, DOB 03/09/1991",
                "I would be grateful if you could see Mr Whitfield, who injured his right knee playing football on 18 October 2026.",
                "He describes a twisting injury with immediate pain, locking and swelling. MRI on 20 November 2026 confirmed a medial meniscal tear of the right knee.",
                "There is no prior history of knee problems. He has mild intermittent asthma, well controlled with a salbutamol inhaler as required, with no exacerbations in the last 3 years.",
                "BMI 24.1 kg/m2. Blood pressure 122/78 mmHg.",
                "Please assess for arthroscopic repair.",
            ],
        },
    },
    {
        "customer": {
            "customer_id": "CUST-1003",
            "first_name": "Daniel",
            "last_name": "Okafor",
            "date_of_birth": "1968-02-21",
            "email": "daniel.okafor@example.com",
            "policy_number": "POL-HPR-90145",
            "product_code": "HEALTH-PREMIER",
            "policy_start_date": "2025-09-01",
        },
        "claim": {
            "claim_reference": "CLM-2026-0003",
            "claim_type": "OUTPATIENT",
            "treatment_requested": "Cardiology consultation, echocardiogram and exercise tolerance test",
            "estimated_cost_gbp": 1650.00,
            "date_of_service": "2026-12-20",
        },
        "gp_letter": {
            "file": "gp-letter-cust-1003.pdf",
            "practice": "Southwater Health Centre",
            "gp": "Dr Sarah Lewis",
            "date": "1 December 2026",
            "body": [
                "Re: Mr Daniel Okafor, DOB 21/02/1968",
                "I am referring Mr Okafor for a cardiology opinion following two episodes of exertional chest tightness over the past month.",
                "He has essential hypertension, first diagnosed in February 2024, treated with amlodipine 10mg once daily. Today his blood pressure was 168/102 mmHg despite treatment.",
                "Total cholesterol 6.2 mmol/L. HbA1c 39 mmol/mol. BMI 31.0 kg/m2. ECG in surgery showed sinus rhythm with no acute changes.",
                "Please arrange an echocardiogram and exercise tolerance test as you see fit.",
            ],
        },
    },
]


def build_gp_letter(spec: dict) -> Path:
    path = GP_DIR / spec["file"]
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm)
    story = [
        Paragraph(spec["practice"], H2),
        Paragraph(f"Date: {spec['date']}", BODY),
        Paragraph("To: Private Medical Insurance Claims Team", BODY),
        Spacer(1, 10),
    ]
    story += [Paragraph(line, BODY) for line in spec["body"]]
    story += [Spacer(1, 14), Paragraph(f"Yours sincerely,<br/>{spec['gp']}<br/>General Practitioner", BODY),
              Paragraph("<i>Fictitious sample letter for software testing only.</i>", BODY)]
    doc.build(story)
    return path


# ---------------------------------------------------------------------------
# 3. General health-condition rules (the "database table")
#    operator: <, <=, >, >=, ==, between, present
#    outcome : NOT_COVERED | REFER | COVERED
# ---------------------------------------------------------------------------
CONDITION_RULES = [
    # rule_id, condition_name, synonyms, icd10_prefix, marker, operator, threshold, threshold_max, unit, outcome, rule_text
    ("HCR-001", "Type 2 Diabetes Mellitus", "type 2 diabetes;T2DM;diabetes mellitus type 2;non-insulin dependent diabetes", "E11",
     "HbA1c", "<", 44, None, "mmol/mol", "NOT_COVERED",
     "Diabetes where HbA1c is less than 44 mmol/mol is not covered."),
    ("HCR-002", "Type 2 Diabetes Mellitus", "type 2 diabetes;T2DM;diabetes mellitus type 2", "E11",
     "HbA1c", ">=", 75, None, "mmol/mol", "REFER",
     "Diabetes with HbA1c of 75 mmol/mol or above indicates poor control and must be referred to medical underwriting."),
    ("HCR-003", "Essential Hypertension", "hypertension;high blood pressure;HTN", "I10",
     "systolic_bp", ">=", 160, None, "mmHg", "REFER",
     "Hypertension with systolic blood pressure of 160 mmHg or above must be referred to medical underwriting."),
    ("HCR-004", "Essential Hypertension", "hypertension;high blood pressure;HTN", "I10",
     "diastolic_bp", ">=", 100, None, "mmHg", "REFER",
     "Hypertension with diastolic blood pressure of 100 mmHg or above must be referred to medical underwriting."),
    ("HCR-005", "Obesity", "obese;morbid obesity;severe obesity", "E66",
     "BMI", ">=", 40, None, "kg/m2", "NOT_COVERED",
     "Treatment where BMI is 40 kg/m2 or above and obesity is the primary reason for treatment is not covered."),
    ("HCR-006", "Asthma", "bronchial asthma;intermittent asthma", "J45",
     None, "present", None, None, None, "COVERED",
     "Acute exacerbations of asthma are covered until stabilised; routine asthma management follows the product handbook."),
    ("HCR-007", "Chronic Kidney Disease", "CKD;chronic renal failure", "N18",
     "eGFR", "<", 30, None, "mL/min/1.73m2", "NOT_COVERED",
     "Chronic kidney disease with eGFR below 30 (stage 4 or 5) is not covered."),
    ("HCR-008", "Hypercholesterolaemia", "high cholesterol;hyperlipidaemia", "E78",
     "total_cholesterol", ">=", 7.5, None, "mmol/L", "REFER",
     "Total cholesterol of 7.5 mmol/L or above must be referred to medical underwriting."),
    ("HCR-009", "Meniscal Tear", "torn meniscus;meniscus tear;medial meniscal tear;lateral meniscal tear", "S83.2",
     None, "present", None, None, None, "COVERED",
     "Acute meniscal tears caused by injury are covered as an acute musculoskeletal condition."),
    ("HCR-010", "Pre-diabetes", "impaired glucose tolerance;non-diabetic hyperglycaemia", "R73",
     "HbA1c", "between", 42, 47, "mmol/mol", "REFER",
     "HbA1c between 42 and 47 mmol/mol (pre-diabetes range) must be referred to medical underwriting."),
]

CSV_HEADER = ["rule_id", "condition_name", "synonyms", "icd10_prefix", "marker", "operator",
              "threshold", "threshold_max", "unit", "outcome", "rule_text", "effective_from"]


def build_conditions_csv() -> Path:
    path = ROOT / "health_conditions.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_HEADER)
        for r in CONDITION_RULES:
            w.writerow([*("" if v is None else v for v in r), "2026-01-01"])
    return path


def main() -> None:
    for d in (HANDBOOK_DIR, GP_DIR, CLAIMS_DIR):
        d.mkdir(parents=True, exist_ok=True)
    for code, spec in HANDBOOKS.items():
        print("handbook :", build_handbook(code, spec).relative_to(ROOT.parent))
    for c in CUSTOMERS:
        print("gp letter:", build_gp_letter(c["gp_letter"]).relative_to(ROOT.parent))
        claim_path = CLAIMS_DIR / f"{c['customer']['customer_id'].lower()}.json"
        claim_path.write_text(json.dumps({
            "customer": c["customer"],
            "claim": c["claim"],
            "gp_letter_file": f"sample_data/gp_letters/{c['gp_letter']['file']}",
        }, indent=2))
        print("claim    :", claim_path.relative_to(ROOT.parent))
    print("rules    :", build_conditions_csv().relative_to(ROOT.parent))


if __name__ == "__main__":
    main()
