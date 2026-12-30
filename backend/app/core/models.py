"""Embedding models for search. Keep the original structured model import available."""

import logging
from functools import lru_cache

from langchain_core.embeddings import Embeddings
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.core.gemini import structured as structured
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
            log.warning("Vertex embeddings unavailable; using the local model")
    return LocalEmbeddings()
