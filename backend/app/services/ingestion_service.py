"""Heading-aware Markdown chunking and idempotent PostgreSQL knowledge ingestion."""

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge import PolicyChunk, PolicyDocument
from app.services.embedding_service import EmbeddingProvider

logger = logging.getLogger(__name__)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_POLICY_ID_RE = re.compile(r"^\s*-\s*\*\*Policy ID\*\*:\s*([A-Za-z0-9_-]+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class ParsedChunk:
    """A single heading-aware chunk parsed from a policy Markdown file."""

    chunk_id: str
    section: str
    chunk_index: int
    content: str


@dataclass(frozen=True)
class ParsedDocument:
    """Parsed policy document metadata and its chunks."""

    policy_id: str
    title: str
    source_path: str
    content_hash: str
    chunks: list[ParsedChunk]


@dataclass(frozen=True)
class IngestionSummary:
    """Summary of an ingestion run."""

    documents_scanned: int
    documents_inserted: int
    documents_updated: int
    documents_unchanged: int
    documents_deleted: int
    chunks_written: int


def _slugify(value: str) -> str:
    slug = _SLUG_RE.sub("-", value.lower()).strip("-")
    return slug or "section"


def _split_section_text(text: str, max_chars: int = 900, overlap: int = 120) -> list[str]:
    """Split a long section into bounded overlapping windows along word boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    windows: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + max_chars, len(cleaned))
        if end < len(cleaned):
            split_at = cleaned.rfind(" ", start + max_chars // 2, end)
            if split_at != -1:
                end = split_at
        window = cleaned[start:end].strip()
        if window:
            windows.append(window)
        if end >= len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return windows


def parse_markdown_policy(
    file_path: Path,
    base_dir: Path,
    max_chunk_chars: int = 900,
    overlap_chars: int = 120,
) -> ParsedDocument:
    """Parse a Markdown policy file into metadata and heading-aware chunks."""
    raw_text = file_path.read_text(encoding="utf-8")
    normalized_text = raw_text.replace("\r\n", "\n").strip()
    content_hash = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()

    try:
        rel_path = file_path.relative_to(base_dir.parent).as_posix()
    except ValueError:
        rel_path = f"knowledge_base/{file_path.name}"

    lines = normalized_text.splitlines()
    title = file_path.stem.replace("_", " ").title()
    for line in lines:
        if line.startswith("# "):
            title = line[2:].strip()
            break

    policy_id_match = _POLICY_ID_RE.search(normalized_text)
    policy_id = policy_id_match.group(1).strip() if policy_id_match else _slugify(file_path.stem)

    sections: list[tuple[str, list[str]]] = []
    current_section: str | None = None
    current_lines: list[str] = []

    for line in lines:
        if line.startswith("## "):
            if current_section is not None:
                sections.append((current_section, current_lines))
            current_section = line[3:].strip()
            current_lines = []
        elif current_section is not None:
            current_lines.append(line)

    if current_section is not None:
        sections.append((current_section, current_lines))

    chunks: list[ParsedChunk] = []
    chunk_index = 0
    for section_name, section_lines in sections:
        section_body = "\n".join(section_lines).strip()
        for sub_idx, window in enumerate(
            _split_section_text(section_body, max_chars=max_chunk_chars, overlap=overlap_chars)
        ):
            section_slug = _slugify(section_name)
            chunk_id = f"{policy_id}:{section_slug}:{sub_idx}"
            enriched_content = f"{title} — {section_name}\n{window}"
            chunks.append(
                ParsedChunk(
                    chunk_id=chunk_id,
                    section=section_name,
                    chunk_index=chunk_index,
                    content=enriched_content,
                )
            )
            chunk_index += 1

    return ParsedDocument(
        policy_id=policy_id,
        title=title,
        source_path=rel_path,
        content_hash=content_hash,
        chunks=chunks,
    )


def ingest_knowledge_base(
    db: Session,
    knowledge_base_dir: Path,
    embedding_provider: EmbeddingProvider,
    max_chunk_chars: int = 900,
    overlap_chars: int = 120,
) -> IngestionSummary:
    """Idempotently ingest Markdown policy documents into PostgreSQL with pgvector."""
    if not knowledge_base_dir.exists() or not knowledge_base_dir.is_dir():
        raise FileNotFoundError(f"Knowledge base directory not found: {knowledge_base_dir}")

    md_files = sorted(knowledge_base_dir.glob("*.md"))
    parsed_docs = [
        parse_markdown_policy(
            file_path=path,
            base_dir=knowledge_base_dir,
            max_chunk_chars=max_chunk_chars,
            overlap_chars=overlap_chars,
        )
        for path in md_files
    ]

    existing_docs = {
        doc.source_path: doc
        for doc in db.scalars(select(PolicyDocument)).all()
    }
    seen_paths = {doc.source_path for doc in parsed_docs}

    inserted = 0
    updated = 0
    unchanged = 0
    deleted = 0
    chunks_written = 0

    for source_path, existing in existing_docs.items():
        if source_path not in seen_paths:
            db.delete(existing)
            deleted += 1

    for parsed in parsed_docs:
        existing = existing_docs.get(parsed.source_path)
        if (
            existing is not None
            and existing.content_hash == parsed.content_hash
            and existing.chunks
        ):
            unchanged += 1
            continue

        embeddings = embedding_provider.embed_documents([c.content for c in parsed.chunks])
        if len(embeddings) != len(parsed.chunks):
            raise ValueError("Embedding count does not match chunk count")
        for vec in embeddings:
            if len(vec) != embedding_provider.dimension:
                raise ValueError(
                    f"Expected {embedding_provider.dimension}-dim embedding, got {len(vec)}"
                )

        if existing is None:
            doc_model = PolicyDocument(
                policy_id=parsed.policy_id,
                title=parsed.title,
                source_path=parsed.source_path,
                content_hash=parsed.content_hash,
            )
            db.add(doc_model)
            db.flush()
            inserted += 1
        else:
            existing.policy_id = parsed.policy_id
            existing.title = parsed.title
            existing.content_hash = parsed.content_hash
            existing.chunks.clear()
            db.flush()
            doc_model = existing
            updated += 1

        for chunk, vector in zip(parsed.chunks, embeddings, strict=True):
            db.add(
                PolicyChunk(
                    document_id=doc_model.id,
                    chunk_id=chunk.chunk_id,
                    section=chunk.section,
                    chunk_index=chunk.chunk_index,
                    content=chunk.content,
                    embedding=vector,
                )
            )
            chunks_written += 1

    db.commit()
    summary = IngestionSummary(
        documents_scanned=len(parsed_docs),
        documents_inserted=inserted,
        documents_updated=updated,
        documents_unchanged=unchanged,
        documents_deleted=deleted,
        chunks_written=chunks_written,
    )
    logger.info("Knowledge base ingestion complete: %s", summary)
    return summary
