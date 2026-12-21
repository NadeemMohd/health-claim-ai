"""Lazily-created Azure clients. Uses API keys when provided, otherwise Managed Identity (DefaultAzureCredential)."""
from __future__ import annotations

from functools import lru_cache

from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from azure.storage.blob import BlobServiceClient, ContainerClient
from openai import AzureOpenAI

from . import config


@lru_cache(maxsize=1)
def _credential():
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential()


@lru_cache(maxsize=1)
def openai_client() -> AzureOpenAI:
    if not config.AOAI_ENDPOINT:
        raise RuntimeError("AZURE_OPENAI_ENDPOINT is not configured")
    if config.AOAI_KEY:
        return AzureOpenAI(azure_endpoint=config.AOAI_ENDPOINT, api_key=config.AOAI_KEY,
                           api_version=config.AOAI_API_VERSION)
    from azure.identity import get_bearer_token_provider
    token_provider = get_bearer_token_provider(_credential(), "https://cognitiveservices.azure.com/.default")
    return AzureOpenAI(azure_endpoint=config.AOAI_ENDPOINT, azure_ad_token_provider=token_provider,
                       api_version=config.AOAI_API_VERSION)


@lru_cache(maxsize=4)
def search_client(index_name: str) -> SearchClient:
    if not config.SEARCH_ENDPOINT:
        raise RuntimeError("AZURE_SEARCH_ENDPOINT is not configured")
    credential = AzureKeyCredential(config.SEARCH_KEY) if config.SEARCH_KEY else _credential()
    return SearchClient(config.SEARCH_ENDPOINT, index_name, credential)


@lru_cache(maxsize=1)
def gp_letter_container() -> ContainerClient:
    if config.GP_LETTER_STORAGE_CONNECTION:
        service = BlobServiceClient.from_connection_string(config.GP_LETTER_STORAGE_CONNECTION)
    elif config.GP_LETTER_STORAGE_ACCOUNT_URL:
        service = BlobServiceClient(config.GP_LETTER_STORAGE_ACCOUNT_URL, credential=_credential())
    else:
        raise RuntimeError("Set GP_LETTER_STORAGE_CONNECTION or GP_LETTER_STORAGE_ACCOUNT_URL")
    container = service.get_container_client(config.GP_LETTER_CONTAINER)
    if not container.exists():
        container.create_container()
    return container


def embed(text: str) -> list[float]:
    kwargs = {"model": config.EMBEDDING_DEPLOYMENT, "input": [text]}
    if "text-embedding-3" in (config.EMBEDDING_DEPLOYMENT or ""):
        kwargs["dimensions"] = config.EMBEDDING_DIMENSIONS
    return openai_client().embeddings.create(**kwargs).data[0].embedding
