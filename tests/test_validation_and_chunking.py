import base64
import json

from conftest import ROOT
from shared.pdf_utils import pdf_to_text
from shared.validation import validate_request

PRODUCTS = ["HEALTH-ESSENTIAL", "HEALTH-PLUS", "HEALTH-PREMIER"]


def sample_body(customer="cust-1002"):
    claim = json.loads((ROOT / "sample_data" / "claims" / f"{customer}.json").read_text())
    pdf = (ROOT / claim["gp_letter_file"]).read_bytes()
    return {"customer": claim["customer"], "claim": claim["claim"],
            "gp_letter": {"filename": "letter.pdf", "content_base64": base64.b64encode(pdf).decode()}}


def test_valid_request():
    errors, pdf = validate_request(sample_body(), PRODUCTS, 10_000_000)
    assert errors == [] and pdf.startswith(b"%PDF")


def test_filter_injection_rejected():
    body = sample_body()
    body["customer"]["product_code"] = "HEALTH-PLUS' or product_code ne 'x"
    errors, _ = validate_request(body, PRODUCTS, 10_000_000)
    assert any("product_code" in e for e in errors)


def test_non_pdf_rejected():
    body = sample_body()
    body["gp_letter"]["content_base64"] = base64.b64encode(b"hello").decode()
    errors, _ = validate_request(body, PRODUCTS, 10_000_000)
    assert "gp_letter must be a PDF document" in errors


def test_gp_letter_text_extraction():
    text, pages = pdf_to_text((ROOT / "sample_data" / "gp_letters" / "gp-letter-cust-1001.pdf").read_bytes())
    assert pages == 1 and "HbA1c" in text and "41 mmol/mol" in text


def test_handbook_chunked_per_clause():
    from chunking import chunk_handbook, extract_pages
    chunks = chunk_handbook(extract_pages(ROOT / "sample_data" / "handbooks" / "health-essential-customer-handbook.pdf"))
    ids = [c.clause_id for c in chunks]
    assert "HE-4.2" in ids and len(ids) == len(set(ids))
    diabetes = next(c for c in chunks if c.clause_id == "HE-4.2")
    assert diabetes.section_title.startswith("Section 4") and "diabetes" in diabetes.content.lower()
