"""The embedding model used for search."""

from functools import lru_cache

from langchain_core.embeddings import Embeddings
from langchain_google_genai import GoogleGenerativeAIEmbeddings

from app.core.settings import get_settings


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
    """Vertex when a project is set, otherwise the local model.

    Never one in place of the other: the saved index only works with the model that built it,
    so a Vertex failure is an error to retry.
    """
    settings = get_settings()
    if not settings.gcp_project_id:
        return LocalEmbeddings()
    return GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        vertexai=True,
        project=settings.gcp_project_id,
        location=settings.embedding_location,
    )
