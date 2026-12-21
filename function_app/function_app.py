"""
Health Claim AI - Azure Durable Functions app (Python v2 programming model).

Endpoints
  POST /api/claims   submit customer details + GP letter (base64 PDF). Waits up to SYNC_WAIT_MS for the
                     result and returns 200 + JSON; if still running, returns 202 + status URLs to poll.

Functions
  submit_claim            HTTP starter (validates, stores the PDF in Blob Storage, starts the orchestration)
  claim_orchestrator      orchestration (see shared/workflow.py)
  extract_clinical_facts  activity: PDF -> text -> GPT structured extraction
  retrieve_policy_clauses activity: Azure AI Search hybrid query on the handbook index
  retrieve_condition_rules activity: Azure AI Search hybrid query on the condition rules index
  adjudicate_claim        activity: GPT grounded recommendation
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

import azure.durable_functions as df
import azure.functions as func

from shared import config, llm, retrieval
from shared.clients import gp_letter_container
from shared.pdf_utils import pdf_to_text
from shared.validation import validate_request
from shared.workflow import claim_workflow

app = df.DFApp(http_auth_level=func.AuthLevel.FUNCTION)
log = logging.getLogger("health_claim_ai")


def _json(status: int, body: dict) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(body), status_code=status, mimetype="application/json")


# ---------------------------------------------------------------------------
# HTTP starter
# ---------------------------------------------------------------------------
@app.route(route="claims", methods=["POST"])
@app.durable_client_input(client_name="client")
async def submit_claim(req: func.HttpRequest, client: df.DurableOrchestrationClient) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return _json(400, {"errors": ["Request body must be valid JSON"]})

    errors, pdf_bytes = validate_request(body, config.ALLOWED_PRODUCTS, config.MAX_PDF_BYTES)
    if errors:
        return _json(400, {"errors": errors})

    claim_ref = body["claim"]["claim_reference"]
    instance_id = f"{claim_ref}-{uuid.uuid4().hex[:8]}"
    blob_name = f"{claim_ref}/{instance_id}.pdf"

    # Store the GP letter in a private container; only the blob name travels through the orchestration,
    # which keeps the medical document out of the Durable Functions history tables.
    await asyncio.to_thread(
        gp_letter_container().upload_blob, blob_name, pdf_bytes, overwrite=True,
        metadata={"claim_reference": claim_ref, "customer_id": body["customer"]["customer_id"]},
    )

    payload = {
        "customer": body["customer"],
        "claim": body["claim"],
        "gp_letter_blob": blob_name,
        "received_utc": datetime.now(timezone.utc).isoformat(),
    }
    await client.start_new("claim_orchestrator", instance_id, payload)
    log.info("Started claim orchestration %s", instance_id)  # no personal data in logs

    return await client.wait_for_completion_or_create_check_status_response(
        req, instance_id, timeout_in_milliseconds=config.SYNC_WAIT_MS)


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------
@app.orchestration_trigger(context_name="context")
def claim_orchestrator(context: df.DurableOrchestrationContext):
    result = yield from claim_workflow(context)
    return result


# ---------------------------------------------------------------------------
# Activities
# ---------------------------------------------------------------------------
@app.activity_trigger(input_name="payload")
def extract_clinical_facts(payload: dict) -> dict:
    data = gp_letter_container().download_blob(payload["blob_name"]).readall()
    text, pages = pdf_to_text(data)
    if len(text) < 50:
        return {"error": "NO_TEXT",
                "message": "GP letter has no extractable text (possibly scanned). OCR is required - refer to a handler."}
    facts, meta = llm.extract_clinical_facts(text)
    return {"facts": facts, "meta": {**meta, "pages": pages, "characters": len(text)}}


@app.activity_trigger(input_name="payload")
def retrieve_policy_clauses(payload: dict) -> list:
    return retrieval.retrieve_policy_clauses(
        product_code=payload["product_code"],
        treatment=payload["treatment"],
        claim_type=payload["claim_type"],
        condition_names=payload.get("condition_names", []),
    )


@app.activity_trigger(input_name="payload")
def retrieve_condition_rules(payload: dict) -> dict:
    return retrieval.retrieve_condition_rules(payload.get("conditions", []))


@app.activity_trigger(input_name="payload")
def adjudicate_claim(payload: dict) -> dict:
    assessment, meta = llm.adjudicate(payload)
    return {"assessment": assessment, "meta": meta}
