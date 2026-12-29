"""Gemini and embeddings: Vertex AI first, the free option if that is not available."""

import logging
from functools import lru_cache
from typing import Any

from langchain_core.embeddings import Embeddings
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from pydantic import BaseModel

from app.core.settings import get_settings

log = logging.getLogger(__name__)


class LocalEmbeddings(Embeddings):
    """all-MiniLM-L6-v2 on the CPU. Free, no network after the first download."""

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self.model = DefaultEmbeddingFunction()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self.model(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


@lru_cache
def embeddings() -> Embeddings:
    """Chosen once: vectors from different models cannot be mixed in one index."""
    settings = get_settings()
    if settings.gcp_project_id:
        try:
            vertex = GoogleGenerativeAIEmbeddings(
                model=settings.embedding_model,
                vertexai=True,
                project=settings.gcp_project_id,
                location=settings.embedding_location,
            )
            try:
                vertex.embed_query("ready")
            except Exception as error:
                # A full quota passes in a minute. Switching models would break the saved index.
                if "RESOURCE_EXHAUSTED" not in str(error):
                    raise
            return vertex
        except Exception:
            log.warning("Vertex embeddings unavailable; using the local model", exc_info=True)
    return LocalEmbeddings()


@lru_cache
def structured(schema: type[BaseModel]) -> Runnable[Any, Any]:
    """Gemini that answers in this schema. The graph does the retries, so the client does not."""
    settings = get_settings()
    vertex = ChatGoogleGenerativeAI(
        model=settings.gemini_model,
        vertexai=True,
        project=settings.gcp_project_id,
        location=settings.gemini_location,
        max_retries=0,
    ).with_structured_output(schema)
    if not settings.gemini_api_key:
        return vertex
    free = ChatGoogleGenerativeAI(
        model=settings.gemini_model, google_api_key=settings.gemini_api_key, max_retries=0
    ).with_structured_output(schema)
    return vertex.with_fallbacks([free])
