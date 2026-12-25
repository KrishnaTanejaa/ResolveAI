"""CLI command to ingest Markdown HR/IT policies into PostgreSQL pgvector."""

import logging
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.services.embedding_service import get_embedding_provider
from app.services.ingestion_service import ingest_knowledge_base

logger = logging.getLogger(__name__)


def main() -> None:
    """Run idempotent knowledge base ingestion using configured settings."""
    settings = get_settings()
    configure_logging(settings.log_level)

    kb_dir = Path(settings.knowledge_base_dir).resolve()
    provider = get_embedding_provider()

    with SessionLocal() as db:
        summary = ingest_knowledge_base(
            db=db,
            knowledge_base_dir=kb_dir,
            embedding_provider=provider,
        )

    print(
        f"Ingestion complete: scanned={summary.documents_scanned}, "
        f"inserted={summary.documents_inserted}, updated={summary.documents_updated}, "
        f"unchanged={summary.documents_unchanged}, deleted={summary.documents_deleted}, "
        f"chunks_written={summary.chunks_written}"
    )


if __name__ == "__main__":
    main()
