from shared.decision import finalise

CUSTOMER = {"date_of_birth": "1991-09-03"}
FACTS = {"patient_date_of_birth": "1991-09-03", "conditions": [{"name": "x"}]}
RULES = {"evaluated": [{"rule_id": "HCR-009"}], "unconfirmed_candidates": []}


def assessment(decision="APPROVE", confidence=0.9, cites=("HP-3.2",)):
    return {"decision": decision, "confidence": confidence,
            "reasons": [{"statement": "s", "citations": list(cites)}]}


def test_clean_approval_passes():
    out = finalise(CUSTOMER, FACTS, RULES, None, assessment(), ["HP-3.2"], 0.7)
    assert out["recommendation"] == "APPROVE" and not out["requires_human_review"]


def test_hallucinated_citation_forces_refer():
    out = finalise(CUSTOMER, FACTS, RULES, None, assessment(cites=("HP-9.9",)), ["HP-3.2"], 0.7)
    assert out["recommendation"] == "REFER" and out["requires_human_review"]


def test_low_confidence_forces_refer():
    out = finalise(CUSTOMER, FACTS, RULES, None, assessment(confidence=0.4), ["HP-3.2"], 0.7)
    assert out["recommendation"] == "REFER"


def test_rule_decline_with_llm_approve_goes_to_human():
    out = finalise(CUSTOMER, FACTS, RULES, "DECLINE", assessment(), ["HP-3.2"], 0.7)
    assert out["recommendation"] == "REFER"


def test_rule_decline_agreed_by_llm():
    out = finalise(CUSTOMER, FACTS, RULES, "DECLINE", assessment("DECLINE"), ["HP-3.2"], 0.7)
    assert out["recommendation"] == "DECLINE" and out["requires_human_review"]


def test_dob_mismatch_forces_refer():
    out = finalise({"date_of_birth": "1990-01-01"}, FACTS, RULES, None, assessment(), ["HP-3.2"], 0.7)
    assert out["recommendation"] == "REFER"
    assert any("Date of birth" in g for g in out["guardrails_applied"])
