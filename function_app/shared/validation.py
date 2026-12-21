"""Validation of the inbound API request body (pure functions, unit-testable)."""
from __future__ import annotations

import base64
import binascii
import re
from datetime import date
from typing import Any, Dict, List, Tuple

REQUIRED_CUSTOMER = ["customer_id", "date_of_birth", "policy_number", "product_code", "policy_start_date"]
REQUIRED_CLAIM = ["claim_reference", "claim_type", "treatment_requested"]
SAFE_CODE = re.compile(r"^[A-Za-z0-9\-_]{1,64}$")


def _is_iso_date(value: Any) -> bool:
    try:
        date.fromisoformat(str(value))
        return True
    except ValueError:
        return False


def validate_request(body: Dict[str, Any], allowed_products: List[str], max_pdf_bytes: int) -> Tuple[List[str], bytes | None]:
    """Return (errors, pdf_bytes). pdf_bytes is None when invalid."""
    errors: List[str] = []
    if not isinstance(body, dict):
        return ["Request body must be a JSON object"], None

    customer = body.get("customer") or {}
    claim = body.get("claim") or {}
    letter = body.get("gp_letter") or {}

    for field in REQUIRED_CUSTOMER:
        if not customer.get(field):
            errors.append(f"customer.{field} is required")
    for field in REQUIRED_CLAIM:
        if not claim.get(field):
            errors.append(f"claim.{field} is required")

    for field in ("date_of_birth", "policy_start_date"):
        if customer.get(field) and not _is_iso_date(customer[field]):
            errors.append(f"customer.{field} must be YYYY-MM-DD")

    product = customer.get("product_code", "")
    # Product code is used in a search filter, so restrict it to a safe character set and known values.
    if product and (not SAFE_CODE.match(product) or (allowed_products and product not in allowed_products)):
        errors.append(f"customer.product_code must be one of {allowed_products}")
    if claim.get("claim_reference") and not SAFE_CODE.match(str(claim["claim_reference"])):
        errors.append("claim.claim_reference may only contain letters, digits, '-' and '_'")

    cost = claim.get("estimated_cost_gbp")
    if cost is not None and (not isinstance(cost, (int, float)) or cost < 0):
        errors.append("claim.estimated_cost_gbp must be a non-negative number")

    pdf_bytes = None
    content = letter.get("content_base64")
    if not content:
        errors.append("gp_letter.content_base64 is required")
    else:
        try:
            pdf_bytes = base64.b64decode(content, validate=True)
        except (binascii.Error, ValueError):
            errors.append("gp_letter.content_base64 is not valid base64")
        if pdf_bytes is not None:
            if not pdf_bytes.startswith(b"%PDF"):
                errors.append("gp_letter must be a PDF document")
            if len(pdf_bytes) > max_pdf_bytes:
                errors.append(f"gp_letter exceeds {max_pdf_bytes} bytes")

    return errors, (pdf_bytes if not errors else None)
