from shared.rules import convert_value, deterministic_outcome, evaluate_all


def candidates(facts, rules_table):
    """Simulate search returning *all* rules for every condition (worst case: noisy retrieval)."""
    return {(c["normalized_name"]): rules_table for c in facts["conditions"]}


def run(case, facts, rules_table):
    f = facts[case]
    return evaluate_all(f["conditions"], f["observations"], candidates(f, rules_table))


def test_diabetes_hba1c_below_44_not_covered(facts, rules_table):
    result = run("CUST-1001", facts, rules_table)
    triggered = {r["rule_id"] for r in result["evaluated"] if r["status"] == "TRIGGERED"}
    assert triggered == {"HCR-001"}
    assert deterministic_outcome(result["evaluated"]) == "DECLINE"


def test_meniscal_tear_and_asthma_covered(facts, rules_table):
    result = run("CUST-1002", facts, rules_table)
    triggered = {r["rule_id"]: r["outcome_if_triggered"] for r in result["evaluated"] if r["status"] == "TRIGGERED"}
    assert triggered == {"HCR-009": "COVERED", "HCR-006": "COVERED"}
    assert deterministic_outcome(result["evaluated"]) is None


def test_hypertension_high_bp_referred(facts, rules_table):
    result = run("CUST-1003", facts, rules_table)
    triggered = {r["rule_id"] for r in result["evaluated"] if r["status"] == "TRIGGERED"}
    assert triggered == {"HCR-003", "HCR-004"}
    # HbA1c 39 must NOT trigger the diabetes rule because the patient has no diabetes diagnosis.
    assert all(r["rule_id"] != "HCR-001" for r in result["evaluated"])
    assert deterministic_outcome(result["evaluated"]) == "REFER"


def test_noise_rules_reported_as_unconfirmed(facts, rules_table):
    result = run("CUST-1003", facts, rules_table)
    assert any(u["rule_id"] == "HCR-005" for u in result["unconfirmed_candidates"])


def test_missing_marker_is_flagged(facts, rules_table):
    f = facts["CUST-1001"]
    f["observations"] = []
    result = evaluate_all(f["conditions"], f["observations"], candidates(f, rules_table))
    statuses = {r["rule_id"]: r["status"] for r in result["evaluated"]}
    assert statuses["HCR-001"] == "MARKER_NOT_REPORTED"


def test_hba1c_percent_converted(facts, rules_table):
    assert convert_value("hba1c", 6.0, "%", "mmol/mol") == 42.1
    f = facts["CUST-1001"]
    f["observations"] = [{"marker": "HbA1c", "value": 5.9, "unit": "%", "measured_date": None}]  # ~41 mmol/mol
    result = evaluate_all(f["conditions"], f["observations"], candidates(f, rules_table))
    r = next(r for r in result["evaluated"] if r["rule_id"] == "HCR-001")
    assert r["converted_value"] == 41.0 and r["status"] == "TRIGGERED"


def test_unconvertible_unit_forces_refer(facts, rules_table):
    f = facts["CUST-1003"]
    for o in f["observations"]:
        if o["marker"] == "systolic_bp":
            o["unit"] = "kPa"
    result = evaluate_all(f["conditions"], f["observations"], candidates(f, rules_table))
    assert any(r["status"] == "UNIT_MISMATCH" for r in result["evaluated"])
    assert deterministic_outcome(result["evaluated"]) == "REFER"
