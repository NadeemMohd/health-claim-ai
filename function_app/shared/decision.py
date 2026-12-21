"""
Final decision guardrails (pure, deterministic, unit-testable).

The LLM recommendation is combined with deterministic checks. The guardrails can only move a decision
towards caution (APPROVE -> REFER), never towards approval. Every DECLINE or REFER goes to a human.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def validate_citations(assessment: Dict[str, Any], clause_ids: List[str], rule_ids: List[str]) -> List[str]:
    """Return citations the model produced that were not in the retrieved evidence."""
    known = set(clause_ids) | set(rule_ids)
    invalid = []
    for reason in assessment.get("reasons", []):
        for cite in reason.get("citations", []):
            if cite not in known:
                invalid.append(cite)
    return sorted(set(invalid))


def identity_check(customer: Dict[str, Any], facts: Dict[str, Any]) -> Optional[str]:
    letter_dob = facts.get("patient_date_of_birth")
    if letter_dob and customer.get("date_of_birth") and letter_dob != customer["date_of_birth"]:
        return f"Date of birth in GP letter ({letter_dob}) does not match the policy record"
    return None


def finalise(customer: Dict[str, Any], facts: Dict[str, Any], rule_eval: Dict[str, Any],
             deterministic: Optional[str], assessment: Dict[str, Any], clause_ids: List[str],
             min_confidence: float) -> Dict[str, Any]:
    llm_decision = assessment.get("decision", "REFER")
    guardrails: List[str] = []

    invalid = validate_citations(assessment, clause_ids, [r["rule_id"] for r in rule_eval.get("evaluated", [])])
    if invalid:
        guardrails.append(f"Model cited evidence that was not retrieved: {invalid}")

    id_issue = identity_check(customer, facts)
    if id_issue:
        guardrails.append(id_issue)

    if not facts.get("conditions"):
        guardrails.append("No medical conditions could be extracted from the GP letter")

    confidence = float(assessment.get("confidence", 0) or 0)
    if confidence < min_confidence:
        guardrails.append(f"Model confidence {confidence:.2f} is below threshold {min_confidence:.2f}")

    if deterministic == "REFER":
        guardrails.append("A health-condition rule requires referral to medical underwriting")
    if deterministic == "DECLINE" and llm_decision != "DECLINE":
        guardrails.append("A NOT_COVERED health-condition rule triggered but the model did not recommend DECLINE")
    if rule_eval.get("unconfirmed_candidates"):
        # Informational only: search found similar rules that did not match deterministically.
        pass

    if guardrails:
        recommendation = "REFER"
    elif deterministic == "DECLINE":
        recommendation = "DECLINE"
    else:
        recommendation = llm_decision

    return {
        "recommendation": recommendation,
        "llm_recommendation": llm_decision,
        "deterministic_rule_outcome": deterministic,
        "guardrails_applied": guardrails,
        "requires_human_review": recommendation != "APPROVE",
        "confidence": confidence,
    }
