"""
Ingest the general health-condition rules table into the health-condition-rules index.

Source options:
  --source csv  (default) reads sample_data/health_conditions.csv
  --source sql            reads dbo.health_condition_rules from Azure SQL (needs ODBC Driver 18 + pyodbc
                          and SQL_CONNECTION_STRING in .env)

Each row is embedded (condition name + synonyms + rule text) so the orchestrator can find the right
rules even when the GP letter uses different wording (e.g. "T2DM" vs "Type 2 Diabetes Mellitus").

Usage:
    python ingestion/ingest_conditions.py
    python ingestion/ingest_conditions.py --source sql
"""
from __future__ import annotations

import argparse
import csv
import os
from typing import Dict, List

from common import CONDITIONS_INDEX, PROJECT_ROOT, embed_texts, search_client, upload_in_batches

COLUMNS = ["rule_id", "condition_name", "synonyms", "icd10_prefix", "marker", "operator",
           "threshold", "threshold_max", "unit", "outcome", "rule_text", "effective_from"]


def read_csv() -> List[Dict]:
    path = PROJECT_ROOT / "sample_data" / "health_conditions.csv"
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_sql() -> List[Dict]:
    import pyodbc  # optional dependency

    conn = pyodbc.connect(os.environ["SQL_CONNECTION_STRING"])
    cur = conn.cursor()
    cur.execute(f"SELECT {', '.join(COLUMNS)} FROM dbo.health_condition_rules")
    rows = [dict(zip(COLUMNS, r)) for r in cur.fetchall()]
    conn.close()
    return rows


def to_float(value) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    return float(value)


def blank_to_none(value) -> str | None:
    return None if value is None or str(value).strip() == "" else str(value)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["csv", "sql"], default="csv")
    args = parser.parse_args()

    rows = read_csv() if args.source == "csv" else read_sql()
    texts = [f"{r['condition_name']} ({r['synonyms']}). ICD-10 {r['icd10_prefix']}. {r['rule_text']}" for r in rows]
    vectors = embed_texts(texts)

    docs = []
    for r, v in zip(rows, vectors):
        docs.append({
            "id": r["rule_id"],
            "rule_id": r["rule_id"],
            "condition_name": r["condition_name"],
            "synonyms": blank_to_none(r["synonyms"]),
            "icd10_prefix": blank_to_none(r["icd10_prefix"]),
            "marker": blank_to_none(r["marker"]),
            "operator": r["operator"],
            "threshold": to_float(r["threshold"]),
            "threshold_max": to_float(r["threshold_max"]),
            "unit": blank_to_none(r["unit"]),
            "outcome": r["outcome"],
            "rule_text": r["rule_text"],
            "effective_from": str(r["effective_from"]),
            "content_vector": v,
        })
    n = upload_in_batches(search_client(CONDITIONS_INDEX), docs)
    print(f"done: {n} condition rules indexed into '{CONDITIONS_INDEX}' from {args.source}")


if __name__ == "__main__":
    main()
