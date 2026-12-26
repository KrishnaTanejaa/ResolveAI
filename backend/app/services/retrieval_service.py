"""Semantic retrieval over PostgreSQL pgvector policy chunks."""

import time
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import PolicyChunk, PolicyDocument
from app.services.embedding_service import EmbeddingProvider


@dataclass(frozen=True)
class RetrievedChunk:
    """A retrieved policy chunk with source metadata and uncalibrated cosine similarity."""

    chunk_id: str
    policy_id: str
    document: str
    section: str
    source: str
    content: str
    similarity_score: float


def retrieve_relevant_chunks_with_timings(
    db: Session,
    query: str,
    embedding_provider: EmbeddingProvider,
    top_k: int = 3,
    relevance_threshold: float = 0.35,
) -> tuple[list[RetrievedChunk], dict[str, float]]:
    """Retrieve top-k chunks and return monotonic stage timings (embedding_ms, retrieval_ms)."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return [], {}

    bounded_top_k = max(1, min(top_k, 10))
    emb_start = time.perf_counter()
    query_embedding = embedding_provider.embed_query(cleaned_query)
    embedding_ms = round((time.perf_counter() - emb_start) * 1000.0, 2)

    if len(query_embedding) != embedding_provider.dimension:
        raise ValueError(
            f"Expected {embedding_provider.dimension}-dim query embedding, "
            f"got {len(query_embedding)}"
        )

    ret_start = time.perf_counter()
    distance_expr = PolicyChunk.embedding.cosine_distance(query_embedding)
    stmt = (
        select(PolicyChunk, PolicyDocument, distance_expr.label("distance"))
        .join(PolicyDocument, PolicyChunk.document_id == PolicyDocument.id)
        .order_by(distance_expr.asc())
        .limit(bounded_top_k)
    )

    rows = db.execute(stmt).all()
    vector_retrieval_ms = round((time.perf_counter() - ret_start) * 1000.0, 2)

    results: list[RetrievedChunk] = []
    for chunk, doc, distance in rows:
        similarity = 1.0 - float(distance)
        if similarity < relevance_threshold:
            continue
        results.append(
            RetrievedChunk(
                chunk_id=chunk.chunk_id,
                policy_id=doc.policy_id,
                document=doc.title,
                section=chunk.section,
                source=doc.source_path,
                content=chunk.content,
                similarity_score=round(similarity, 4),
            )
        )
    return results, {
        "embedding_ms": embedding_ms,
        "vector_retrieval_ms": vector_retrieval_ms,
    }


def retrieve_relevant_chunks(
    db: Session,
    query: str,
    embedding_provider: EmbeddingProvider,
    top_k: int = 3,
    relevance_threshold: float = 0.35,
) -> list[RetrievedChunk]:
    """Retrieve the top-k policy chunks above the relevance threshold.

    Uses exact pgvector cosine distance (`1 - cosine_similarity`).
    Note: similarity scores are uncalibrated vector-space ranking metrics,
    not calibrated confidence probabilities.
    """
    chunks, _ = retrieve_relevant_chunks_with_timings(
        db=db,
        query=query,
        embedding_provider=embedding_provider,
        top_k=top_k,
        relevance_threshold=relevance_threshold,
    )
    return chunks
