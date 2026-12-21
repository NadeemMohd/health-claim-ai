"""
Orchestration logic, kept separate from function_app.py so it can be unit-tested with a fake context.

Durable Functions rules respected here:
  - no I/O or clock calls in the orchestrator (all I/O happens in activities)
  - time comes from context.current_utc_datetime
  - only deterministic, pure functions are executed inline (rule evaluation, guardrails)

Flow:
  extract_clinical_facts  (blob -> PDF text -> GPT structured extraction)
        |
        +--> retrieve_policy_clauses   (Azure AI Search, handbook index, filtered by product)  } in parallel
        +--> retrieve_condition_rules  (Azure AI Search, condition rules index)                 }
        |
  evaluate rules deterministically (inline)
        |
  adjudicate_claim (GPT, grounded on retrieved clauses + rule results)
        |
  guardrails + final recommendation (inline) -> returned to the API caller
"""
from __future__ import annotations

from typing import Any, Dict

from . import config
from .decision import finalise
from .rules import deterministic_outcome, evaluate_all

try:  # the real SDK in Azure; tests pass a fake context and do not need it
    from azure.durable_functions import RetryOptions
except ImportError:  # pragma: no cover
    RetryOptions = None  # type: ignore


def _retry():
    return RetryOptions(first_retry_interval_in_milliseconds=5000, max_number_of_attempts=3) if RetryOptions else None


def claim_workflow(context) -> Any:
    request: Dict[str, Any] = context.get_input()
    customer, claim = request["customer"], request["claim"]
    started = context.current_utc_datetime.isoformat()
    retry = _retry()

    # 1. Read the GP letter and extract structured clinical facts.
    context.set_custom_status({"stage": "extracting_gp_letter"})
    extraction = yield context.call_activity_with_retry(
        "extract_clinical_facts", retry, {"blob_name": request["gp_letter_blob"]})

    if extraction.get("error"):
        return {
            "claim_reference": claim["claim_reference"],
            "customer_id": customer["customer_id"],
            "orchestration_instance_id": context.instance_id,
            "status": "COMPLETED_WITH_ERRORS",
            "recommendation": "REFER",
            "requires_human_review": True,
            "guardrails_applied": [extraction.get("message", extraction["error"])],
            "audit": {"started_utc": started, "completed_utc": context.current_utc_datetime.isoformat()},
        }

    facts = extraction["facts"]
    condition_names = [c.get("normalized_name") or c.get("name") for c in facts.get("conditions", [])]

    # 2. Retrieve policy clauses and candidate health rules in parallel (fan-out / fan-in).
    context.set_custom_status({"stage": "retrieving_evidence"})
    clauses, candidates = yield context.task_all([
        context.call_activity_with_retry("retrieve_policy_clauses", retry, {
            "product_code": customer["product_code"],
            "treatment": claim["treatment_requested"],
            "claim_type": claim["claim_type"],
            "condition_names": condition_names,
        }),
        context.call_activity_with_retry("retrieve_condition_rules", retry, {
            "conditions": facts.get("conditions", []),
        }),
    ])

    # 3. Deterministic rule evaluation (exact thresholds, auditable).
    rule_eval = evaluate_all(facts.get("conditions", []), facts.get("observations", []), candidates)
    deterministic = deterministic_outcome(rule_eval["evaluated"])

    # 4. Grounded LLM adjudication. Data minimisation: no name, email or DOB is sent to this step.
    context.set_custom_status({"stage": "adjudicating"})
    clinical = {k: v for k, v in facts.items() if k not in ("patient_name", "patient_date_of_birth")}
    case = {
        "policy": {
            "product_code": customer["product_code"],
            "policy_start_date": customer["policy_start_date"],
        },
        "claim": {k: claim.get(k) for k in ("claim_type", "treatment_requested", "estimated_cost_gbp", "date_of_service")},
        "clinical_facts": clinical,
        "health_rule_results": rule_eval["evaluated"],
        "policy_clauses": [{k: c.get(k) for k in ("clause_id", "clause_title", "section_title", "content")} for c in clauses],
    }
    adjudication = yield context.call_activity_with_retry("adjudicate_claim", retry, case)
    assessment = adjudication["assessment"]

    # 5. Guardrails and final recommendation.
    final = finalise(customer, facts, rule_eval, deterministic, assessment,
                     [c["clause_id"] for c in clauses], config.MIN_CONFIDENCE)

    context.set_custom_status({"stage": "completed", "recommendation": final["recommendation"]})
    return {
        "claim_reference": claim["claim_reference"],
        "customer_id": customer["customer_id"],
        "policy_number": customer["policy_number"],
        "product_code": customer["product_code"],
        "orchestration_instance_id": context.instance_id,
        "status": "COMPLETED",
        **final,
        "summary": assessment.get("summary"),
        "reasons": assessment.get("reasons"),
        "moratorium_assessment": assessment.get("moratorium_assessment"),
        "benefit_limit_check": assessment.get("benefit_limit_check"),
        "missing_information": assessment.get("missing_information"),
        "health_rule_results": rule_eval["evaluated"],
        "unconfirmed_rule_candidates": rule_eval["unconfirmed_candidates"],
        "extracted_clinical_facts": facts,
        "evidence": [
            {k: c.get(k) for k in ("clause_id", "clause_title", "source_file", "page_number", "document_version", "search_score")}
            for c in clauses
        ],
        "audit": {
            "started_utc": started,
            "completed_utc": context.current_utc_datetime.isoformat(),
            "gp_letter_blob": request["gp_letter_blob"],
            "extraction_model": extraction.get("meta"),
            "adjudication_model": adjudication.get("meta"),
        },
    }
