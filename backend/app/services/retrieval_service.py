"""Semantic retrieval over PostgreSQL pgvector policy chunks."""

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
    cleaned_query = query.strip()
    if not cleaned_query:
        return []

    bounded_top_k = max(1, min(top_k, 10))
    query_embedding = embedding_provider.embed_query(cleaned_query)
    if len(query_embedding) != embedding_provider.dimension:
        raise ValueError(
            f"Expected {embedding_provider.dimension}-dim query embedding, "
            f"got {len(query_embedding)}"
        )

    distance_expr = PolicyChunk.embedding.cosine_distance(query_embedding)
    stmt = (
        select(PolicyChunk, PolicyDocument, distance_expr.label("distance"))
        .join(PolicyDocument, PolicyChunk.document_id == PolicyDocument.id)
        .order_by(distance_expr.asc())
        .limit(bounded_top_k)
    )

    rows = db.execute(stmt).all()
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
    return results
