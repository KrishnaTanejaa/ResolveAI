"""Environment-based application configuration."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env files."""

    app_name: str = Field(default="ResolveAI", alias="APP_NAME")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    database_url: str = Field(
        default="postgresql+psycopg://resolveai:resolveai_dev_password@localhost:5433/resolveai",
        alias="DATABASE_URL",
    )
    test_database_url: str | None = Field(default=None, alias="TEST_DATABASE_URL")

    # Gemini LLM configuration
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.5-flash-lite", alias="GEMINI_MODEL")
    gemini_timeout_seconds: float = Field(default=15.0, alias="GEMINI_TIMEOUT_SECONDS")
    llm_max_retries: int = Field(default=2, alias="LLM_MAX_RETRIES")
    llm_request_deadline_seconds: float = Field(
        default=45.0,
        alias="LLM_REQUEST_DEADLINE_SECONDS",
    )

    # Embedding & RAG configuration
    embedding_model_name: str = Field(
        default="sentence-transformers/all-MiniLM-L6-v2",
        alias="EMBEDDING_MODEL_NAME",
    )
    embedding_dimension: int = Field(default=384, alias="EMBEDDING_DIMENSION")
    prewarm_embeddings: bool = Field(default=True, alias="PREWARM_EMBEDDINGS")
    rag_top_k: int = Field(default=3, alias="RAG_TOP_K")
    rag_relevance_threshold: float = Field(default=0.35, alias="RAG_RELEVANCE_THRESHOLD")
    knowledge_base_dir: str = Field(default="../knowledge_base", alias="KNOWLEDGE_BASE_DIR")
    enable_direct_ticket_api: bool = Field(default=False, alias="ENABLE_DIRECT_TICKET_API")

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
