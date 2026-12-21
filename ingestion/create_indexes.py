"""
Create (or update) the two Azure AI Search indexes:

  1. policy-handbook          - one document per handbook clause, with a vector of the clause text
  2. health-condition-rules   - one document per row of the health_condition_rules table

Both indexes support hybrid search (keyword + vector) and a semantic ranker configuration.

Usage:
    python ingestion/create_indexes.py            # create or update
    python ingestion/create_indexes.py --recreate # delete and recreate (wipes documents)
"""
from __future__ import annotations

import argparse

from azure.core.exceptions import ResourceNotFoundError
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)

from common import CONDITIONS_INDEX, EMBEDDING_DIMENSIONS, HANDBOOK_INDEX, index_client

VECTOR_PROFILE = "hnsw-profile"


def vector_field(name: str = "content_vector") -> SearchField:
    return SearchField(
        name=name,
        type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
        searchable=True,
        vector_search_dimensions=EMBEDDING_DIMENSIONS,
        vector_search_profile_name=VECTOR_PROFILE,
    )


def vector_search() -> VectorSearch:
    return VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
        profiles=[VectorSearchProfile(name=VECTOR_PROFILE, algorithm_configuration_name="hnsw")],
    )


def semantic(title_field: str, content_fields: list[str], keyword_fields: list[str]) -> SemanticSearch:
    return SemanticSearch(configurations=[SemanticConfiguration(
        name="default",
        prioritized_fields=SemanticPrioritizedFields(
            title_field=SemanticField(field_name=title_field),
            content_fields=[SemanticField(field_name=f) for f in content_fields],
            keywords_fields=[SemanticField(field_name=f) for f in keyword_fields],
        ),
    )])


def handbook_index() -> SearchIndex:
    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True, filterable=True),
        SimpleField(name="product_code", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SearchableField(name="product_name", type=SearchFieldDataType.String),
        SimpleField(name="clause_id", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="clause_title", type=SearchFieldDataType.String),
        SearchableField(name="section_title", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="content", type=SearchFieldDataType.String, analyzer_name="en.microsoft"),
        SimpleField(name="source_file", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="page_number", type=SearchFieldDataType.Int32, filterable=True),
        SimpleField(name="document_version", type=SearchFieldDataType.String, filterable=True),
        vector_field(),
    ]
    return SearchIndex(
        name=HANDBOOK_INDEX,
        fields=fields,
        vector_search=vector_search(),
        semantic_search=semantic("clause_title", ["content"], ["section_title", "clause_id"]),
    )


def conditions_index() -> SearchIndex:
    fields = [
        SimpleField(name="id", type=SearchFieldDataType.String, key=True, filterable=True),
        SimpleField(name="rule_id", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="condition_name", type=SearchFieldDataType.String, filterable=True),
        SearchableField(name="synonyms", type=SearchFieldDataType.String),
        SimpleField(name="icd10_prefix", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="marker", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="operator", type=SearchFieldDataType.String),
        SimpleField(name="threshold", type=SearchFieldDataType.Double),
        SimpleField(name="threshold_max", type=SearchFieldDataType.Double),
        SimpleField(name="unit", type=SearchFieldDataType.String),
        SimpleField(name="outcome", type=SearchFieldDataType.String, filterable=True, facetable=True),
        SearchableField(name="rule_text", type=SearchFieldDataType.String, analyzer_name="en.microsoft"),
        SimpleField(name="effective_from", type=SearchFieldDataType.String, filterable=True),
        vector_field(),
    ]
    return SearchIndex(
        name=CONDITIONS_INDEX,
        fields=fields,
        vector_search=vector_search(),
        semantic_search=semantic("condition_name", ["rule_text"], ["synonyms"]),
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--recreate", action="store_true", help="delete existing indexes first")
    args = parser.parse_args()

    client = index_client()
    for index in (handbook_index(), conditions_index()):
        if args.recreate:
            try:
                client.delete_index(index.name)
                print(f"deleted index {index.name}")
            except ResourceNotFoundError:
                pass
        client.create_or_update_index(index)
        print(f"index ready: {index.name}")


if __name__ == "__main__":
    main()
