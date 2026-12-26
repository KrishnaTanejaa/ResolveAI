"""Embedding provider abstraction and lazy-loaded SentenceTransformer implementation."""

import logging
import time
from functools import lru_cache
from typing import Protocol

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class EmbeddingProvider(Protocol):
    """Protocol for text embedding providers."""

    dimension: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Generate normalized embedding vectors for a batch of documents."""
        ...

    def embed_query(self, text: str) -> list[float]:
        """Generate a normalized embedding vector for a single query string."""
        ...


class SentenceTransformerEmbeddingProvider:
    """Lazy-loaded CPU SentenceTransformer provider for 384-dim all-MiniLM-L6-v2 embeddings."""

    def __init__(self, model_name: str, dimension: int = 384) -> None:
        self.model_name = model_name
        self.dimension = dimension
        self._model = None

    @property
    def is_ready(self) -> bool:
        """Return True once the embedding model is loaded in memory."""
        return self._model is not None

    def warmup(self) -> float:
        """Load the embedding model and run a minimal warmup encode; returns elapsed ms."""
        start = time.perf_counter()
        self.embed_query("warmup")
        return round((time.perf_counter() - start) * 1000.0, 2)

    def _get_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading embedding model %s on CPU", self.model_name)
            self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed document chunks with L2 normalization."""
        if not texts:
            return []
        model = self._get_model()
        vectors = model.encode(texts, normalize_embeddings=True, convert_to_numpy=True)
        return [vec.tolist() for vec in vectors]

    def embed_query(self, text: str) -> list[float]:
        """Embed a single query string with L2 normalization."""
        model = self._get_model()
        vector = model.encode([text], normalize_embeddings=True, convert_to_numpy=True)[0]
        return vector.tolist()


@lru_cache
def get_embedding_provider() -> SentenceTransformerEmbeddingProvider:
    """Return a cached singleton SentenceTransformerEmbeddingProvider."""
    settings = get_settings()
    return SentenceTransformerEmbeddingProvider(
        model_name=settings.embedding_model_name,
        dimension=settings.embedding_dimension,
    )
