"""Hybrid (keyword + vector) retrieval from Azure AI Search."""
from __future__ import annotations

from typing import Any, Dict, List

from azure.search.documents.models import VectorizedQuery

from . import config
from .clients import embed, search_client

HANDBOOK_FIELDS = ["clause_id", "clause_title", "section_title", "content", "product_code",
                   "source_file", "page_number", "document_version"]
RULE_FIELDS = ["rule_id", "condition_name", "synonyms", "icd10_prefix", "marker", "operator",
               "threshold", "threshold_max", "unit", "outcome", "rule_text", "effective_from"]


def _hybrid_search(index: str, query: str, select: List[str], top: int, filter_expr: str | None = None) -> List[Dict[str, Any]]:
    vector = VectorizedQuery(vector=embed(query), k_nearest_neighbors=max(top, 10), fields="content_vector")
    kwargs: Dict[str, Any] = {
        "search_text": query,
        "vector_queries": [vector],
        "select": select,
        "top": top,
    }
    if filter_expr:
        kwargs["filter"] = filter_expr
    if config.USE_SEMANTIC_RANKER:
        kwargs["query_type"] = "semantic"
        kwargs["semantic_configuration_name"] = "default"

    results = []
    for doc in search_client(index).search(**kwargs):
        item = {k: doc.get(k) for k in select}
        item["search_score"] = doc.get("@search.score")
        if config.USE_SEMANTIC_RANKER:
            item["reranker_score"] = doc.get("@search.reranker_score")
        results.append(item)
    return results


def _odata_literal(value: str) -> str:
    return value.replace("'", "''")


def retrieve_policy_clauses(product_code: str, treatment: str, claim_type: str, condition_names: List[str],
                            top: int = 6) -> List[Dict[str, Any]]:
    """Two queries merged: (a) what the claim is about, (b) pre-existing/moratorium and exclusions,
    so the model always sees the clauses needed to check eligibility."""
    product_filter = f"product_code eq '{_odata_literal(product_code)}'"
    queries = [
        f"{treatment}. Claim type {claim_type}. Conditions: {', '.join(condition_names) or 'none stated'}",
        "pre-existing conditions moratorium related conditions chronic condition exclusions",
    ]
    merged: Dict[str, Dict[str, Any]] = {}
    for i, q in enumerate(queries):
        for doc in _hybrid_search(config.HANDBOOK_INDEX, q, HANDBOOK_FIELDS, top if i == 0 else 4, product_filter):
            merged.setdefault(doc["clause_id"], doc)
    return list(merged.values())


def retrieve_condition_rules(conditions: List[Dict[str, Any]], top: int = 5) -> Dict[str, List[Dict[str, Any]]]:
    """For each extracted condition, return candidate rules. Final matching is done deterministically in rules.py."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for c in conditions:
        name = c.get("normalized_name") or c.get("name")
        query = f"{name} {c.get('name', '')} ICD-10 {c.get('icd10_code') or ''}".strip()
        out[name] = _hybrid_search(config.CONDITIONS_INDEX, query, RULE_FIELDS, top)
    return out
