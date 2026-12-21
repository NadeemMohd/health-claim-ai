"""Shared configuration and clients for the ingestion scripts (run from your laptop / a build agent)."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Iterable, List

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from dotenv import load_dotenv
from openai import AzureOpenAI

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def env(name: str, default: str | None = None) -> str:
    value = os.getenv(name, default)
    if value is None or value == "":
        raise RuntimeError(f"Missing required setting {name}. Copy .env.example to .env and fill it in.")
    return value


SEARCH_ENDPOINT = env("AZURE_SEARCH_ENDPOINT")
SEARCH_KEY = env("AZURE_SEARCH_API_KEY")
HANDBOOK_INDEX = env("SEARCH_INDEX_HANDBOOK", "policy-handbook")
CONDITIONS_INDEX = env("SEARCH_INDEX_CONDITIONS", "health-condition-rules")

AOAI_ENDPOINT = env("AZURE_OPENAI_ENDPOINT")
AOAI_KEY = env("AZURE_OPENAI_API_KEY")
AOAI_API_VERSION = env("AZURE_OPENAI_API_VERSION", "2024-10-21")
EMBEDDING_DEPLOYMENT = env("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-small")
EMBEDDING_DIMENSIONS = int(env("EMBEDDING_DIMENSIONS", "1536"))


def index_client() -> SearchIndexClient:
    return SearchIndexClient(SEARCH_ENDPOINT, AzureKeyCredential(SEARCH_KEY))


def search_client(index_name: str) -> SearchClient:
    return SearchClient(SEARCH_ENDPOINT, index_name, AzureKeyCredential(SEARCH_KEY))


def openai_client() -> AzureOpenAI:
    return AzureOpenAI(azure_endpoint=AOAI_ENDPOINT, api_key=AOAI_KEY, api_version=AOAI_API_VERSION)


def embed_texts(texts: List[str], batch_size: int = 16) -> List[List[float]]:
    """Embed texts in batches using the AI Foundry embedding deployment, with simple retry on throttling."""
    client = openai_client()
    vectors: List[List[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start:start + batch_size]
        for attempt in range(5):
            try:
                kwargs = {"model": EMBEDDING_DEPLOYMENT, "input": batch}
                # text-embedding-3-* models support shortening; ada-002 does not accept this argument.
                if "text-embedding-3" in EMBEDDING_DEPLOYMENT:
                    kwargs["dimensions"] = EMBEDDING_DIMENSIONS
                resp = client.embeddings.create(**kwargs)
                vectors.extend(d.embedding for d in resp.data)
                break
            except Exception as exc:  # noqa: BLE001 - surface after retries
                if attempt == 4:
                    raise
                wait = 2 ** attempt
                print(f"  embedding call failed ({exc.__class__.__name__}), retrying in {wait}s")
                time.sleep(wait)
    return vectors


def upload_in_batches(client: SearchClient, docs: Iterable[dict], batch_size: int = 100) -> int:
    docs = list(docs)
    ok = 0
    for start in range(0, len(docs), batch_size):
        results = client.merge_or_upload_documents(documents=docs[start:start + batch_size])
        failed = [r for r in results if not r.succeeded]
        for r in failed:
            print(f"  FAILED {r.key}: {r.error_message}")
        ok += len(results) - len(failed)
    return ok
