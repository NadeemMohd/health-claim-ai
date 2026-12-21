"""Drive the orchestration generator with a fake Durable context and fake activity results."""
from datetime import datetime, timezone

from conftest import FACTS
from shared.workflow import claim_workflow


class FakeContext:
    instance_id = "CLM-TEST-1"
    current_utc_datetime = datetime(2026, 12, 19, tzinfo=timezone.utc)

    def __init__(self, request):
        self._request, self.calls, self.status = request, [], None

    def get_input(self):
        return self._request

    def set_custom_status(self, s):
        self.status = s

    def call_activity_with_retry(self, name, retry, payload):
        self.calls.append((name, payload))
        return ("task", name)

    def task_all(self, tasks):
        return ("all", tasks)


def run_workflow(request, activity_results):
    ctx = FakeContext(request)
    gen = claim_workflow(ctx)
    yielded = next(gen)
    try:
        while True:
            if yielded[0] == "all":
                value = [activity_results[t[1]] for t in yielded[1]]
            else:
                value = activity_results[yielded[1]]
            yielded = gen.send(value)
    except StopIteration as stop:
        return stop.value, ctx


REQUEST = {
    "customer": {"customer_id": "CUST-1001", "policy_number": "POL-HE-55021", "product_code": "HEALTH-ESSENTIAL",
                 "policy_start_date": "2024-03-01", "date_of_birth": "1979-04-12"},
    "claim": {"claim_reference": "CLM-2026-0001", "claim_type": "OUTPATIENT",
              "treatment_requested": "Specialist endocrinology consultation", "estimated_cost_gbp": 350},
    "gp_letter_blob": "CLM-2026-0001/x.pdf",
}


def test_end_to_end_decline_flow(rules_table):
    results = {
        "extract_clinical_facts": {"facts": FACTS["CUST-1001"], "meta": {"model": "fake"}},
        "retrieve_policy_clauses": [{"clause_id": "HE-4.2", "clause_title": "Diabetes", "content": "..."}],
        "retrieve_condition_rules": {"Type 2 Diabetes Mellitus": rules_table[:2]},
        "adjudicate_claim": {"assessment": {"decision": "DECLINE", "summary": "Diabetes management is excluded.",
                                            "reasons": [{"statement": "Excluded", "citations": ["HE-4.2", "HCR-001"]}],
                                            "moratorium_assessment": {"applies": "no", "explanation": ""},
                                            "benefit_limit_check": {"within_limit": "yes", "explanation": ""},
                                            "missing_information": [], "confidence": 0.92},
                             "meta": {"model": "fake"}},
    }
    out, ctx = run_workflow(REQUEST, results)
    assert out["recommendation"] == "DECLINE" and out["requires_human_review"]
    assert out["deterministic_rule_outcome"] == "DECLINE"
    assert [c[0] for c in ctx.calls] == ["extract_clinical_facts", "retrieve_policy_clauses",
                                         "retrieve_condition_rules", "adjudicate_claim"]
    adjudication_input = ctx.calls[-1][1]
    # data minimisation: identifiers not sent to the adjudication model
    assert "patient_name" not in adjudication_input["clinical_facts"]
    assert "customer_id" not in str(adjudication_input["policy"])
    assert ctx.status["stage"] == "completed"


def test_unreadable_letter_short_circuits():
    out, ctx = run_workflow(REQUEST, {"extract_clinical_facts": {"error": "NO_TEXT", "message": "scanned"}})
    assert out["recommendation"] == "REFER" and len(ctx.calls) == 1
