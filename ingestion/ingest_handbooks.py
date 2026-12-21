"""
Ingest customer handbook PDFs into the policy-handbook index.

Pipeline: PDF -> text (pypdf) -> clause-level chunks -> embeddings (AI Foundry) -> push to Azure AI Search.

The product code is taken from the file name (e.g. health-plus-customer-handbook.pdf -> HEALTH-PLUS)
or can be passed explicitly with --product for a single file.

Usage:
    python ingestion/ingest_handbooks.py                                   # all PDFs in sample_data/handbooks
    python ingestion/ingest_handbooks.py --file my.pdf --product HEALTH-PLUS --version 2027-01
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

from chunking import chunk_handbook, extract_pages
from common import HANDBOOK_INDEX, PROJECT_ROOT, embed_texts, search_client, upload_in_batches

PRODUCT_NAMES = {
    "HEALTH-ESSENTIAL": "Health Essential",
    "HEALTH-PLUS": "Health Plus",
    "HEALTH-PREMIER": "Health Premier",
}


def product_from_filename(path: Path) -> str:
    stem = path.stem.lower().replace("-customer-handbook", "")
    return stem.upper()


def safe_key(*parts: str) -> str:
    # Search keys allow letters, digits, underscore, dash and equals sign.
    return re.sub(r"[^A-Za-z0-9_\-=]", "_", "-".join(parts))


def ingest_file(path: Path, product_code: str, version: str) -> int:
    pages = extract_pages(path)
    chunks = chunk_handbook(pages)
    if not chunks:
        print(f"  no text extracted from {path.name} - is it a scanned PDF? Use Document Intelligence OCR.")
        return 0

    # Embed title + body so short clauses still carry their topic.
    texts = [f"{c.section_title} | {c.clause_id} {c.clause_title}\n{c.content}" for c in chunks]
    vectors = embed_texts(texts)

    docs = []
    for chunk, vector in zip(chunks, vectors):
        docs.append({
            "id": safe_key(product_code, version, chunk.clause_id),
            "product_code": product_code,
            "product_name": PRODUCT_NAMES.get(product_code, product_code.title()),
            "clause_id": chunk.clause_id,
            "clause_title": chunk.clause_title,
            "section_title": chunk.section_title,
            "content": chunk.content,
            "source_file": path.name,
            "page_number": chunk.page_number,
            "document_version": version,
            "content_vector": vector,
        })
    n = upload_in_batches(search_client(HANDBOOK_INDEX), docs)
    print(f"  {path.name}: {len(chunks)} clauses chunked, {n} documents indexed")
    return n


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, help="single PDF to ingest")
    parser.add_argument("--product", help="product code when using --file")
    parser.add_argument("--version", default="2026-01", help="handbook version label")
    args = parser.parse_args()

    if args.file:
        files = [(args.file, args.product or product_from_filename(args.file))]
    else:
        folder = PROJECT_ROOT / "sample_data" / "handbooks"
        files = [(p, product_from_filename(p)) for p in sorted(folder.glob("*.pdf"))]
    if not files:
        raise SystemExit("No handbook PDFs found. Run: python sample_data/generate_samples.py")

    total = 0
    for path, product in files:
        print(f"ingesting {path.name} as {product}")
        total += ingest_file(path, product, args.version)
    print(f"done: {total} handbook clauses indexed into '{HANDBOOK_INDEX}'")


if __name__ == "__main__":
    main()
