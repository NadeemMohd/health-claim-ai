"""Application settings (Function App configuration / local.settings.json)."""
from __future__ import annotations

import os


def _get(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name, default)
    return None if value == "" else value


# Azure AI Foundry (Azure OpenAI-compatible endpoint)
AOAI_ENDPOINT = _get("AZURE_OPENAI_ENDPOINT")
AOAI_KEY = _get("AZURE_OPENAI_API_KEY")                # leave empty to use Managed Identity
AOAI_API_VERSION = _get("AZURE_OPENAI_API_VERSION", "2024-10-21")
CHAT_DEPLOYMENT = _get("AZURE_OPENAI_CHAT_DEPLOYMENT", "gpt-4.1")
EMBEDDING_DEPLOYMENT = _get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "text-embedding-3-small")
EMBEDDING_DIMENSIONS = int(_get("EMBEDDING_DIMENSIONS", "1536"))
CHAT_TEMPERATURE = _get("CHAT_TEMPERATURE")             # e.g. "0"; leave empty for models that reject temperature

# Azure AI Search
SEARCH_ENDPOINT = _get("AZURE_SEARCH_ENDPOINT")
SEARCH_KEY = _get("AZURE_SEARCH_API_KEY")              # leave empty to use Managed Identity
HANDBOOK_INDEX = _get("SEARCH_INDEX_HANDBOOK", "policy-handbook")
CONDITIONS_INDEX = _get("SEARCH_INDEX_CONDITIONS", "health-condition-rules")
USE_SEMANTIC_RANKER = (_get("USE_SEMANTIC_RANKER", "false") or "false").lower() == "true"

# GP letter storage
GP_LETTER_CONTAINER = _get("GP_LETTER_CONTAINER", "gp-letters")
GP_LETTER_STORAGE_CONNECTION = _get("GP_LETTER_STORAGE_CONNECTION")   # connection string, or ...
GP_LETTER_STORAGE_ACCOUNT_URL = _get("GP_LETTER_STORAGE_ACCOUNT_URL")  # ... account URL + Managed Identity
MAX_PDF_BYTES = int(_get("MAX_PDF_BYTES", str(10 * 1024 * 1024)))

# Behaviour
SYNC_WAIT_MS = int(_get("SYNC_WAIT_MS", "60000"))     # how long the API waits before returning 202 + status URL
MIN_CONFIDENCE = float(_get("MIN_CONFIDENCE", "0.7"))  # below this the recommendation becomes REFER
ALLOWED_PRODUCTS = [p.strip() for p in (_get("ALLOWED_PRODUCTS", "HEALTH-ESSENTIAL,HEALTH-PLUS,HEALTH-PREMIER") or "").split(",") if p.strip()]
