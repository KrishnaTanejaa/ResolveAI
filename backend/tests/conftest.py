"""Pytest fixtures for isolated PostgreSQL integration tests."""

import os
from collections.abc import Generator

# Disable heavy embedding pre-warming during unit/integration tests unless explicitly enabled.
os.environ.setdefault("PREWARM_EMBEDDINGS", "false")

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.session import get_db
from app.main import app

DEFAULT_TEST_DB_URL = (
    "postgresql+psycopg://resolveai:resolveai_dev_password@localhost:5433/resolveai_test"
)


def _get_test_database_url() -> str:
    dev_url = get_settings().database_url
    test_url = os.getenv("TEST_DATABASE_URL", DEFAULT_TEST_DB_URL)
    if test_url == dev_url:
        raise RuntimeError(
            "TEST_DATABASE_URL must point to an isolated test database, "
            "not the development DATABASE_URL."
        )
    return test_url


@pytest.fixture(scope="session")
def test_engine():
    """Create a SQLAlchemy engine for the isolated PostgreSQL test database and run migrations."""
    test_url = _get_test_database_url()
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", test_url)

    # Ensure migrations run against the isolated test database
    os.environ["DATABASE_URL"] = test_url
    get_settings.cache_clear()
    command.upgrade(alembic_cfg, "head")

    engine = create_engine(test_url, pool_pre_ping=True, future=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(test_engine) -> Generator[Session, None, None]:
    """Provide a clean database session per test by truncating tickets beforehand."""
    testing_session_local = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    with testing_session_local() as session:
        session.execute(
            text(
                "TRUNCATE TABLE leave_balances, employees, "
                "policy_chunks, policy_documents, tickets, ticket_drafts CASCADE"
            )
        )
        session.commit()
        yield session
        session.rollback()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated test database session."""

    def override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
