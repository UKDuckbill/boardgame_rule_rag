from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "local"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    internal_api_token: str = "dev-local-internal-token-change-me"

    graph_backend: Literal["memory", "postgres"] = "memory"
    database_url: str = "postgresql://postgres:postgres@localhost:5432/boardgame"

    data_dir: Path = Path("data")
    prompts_dir: Path = Path("backend/prompts")

    qa_stream_timeout_seconds: int = 60
    queue_archive_retention_days: int = 7
    similarity_analogy_threshold: float = 0.72
    allow_realtime_cache_put: bool = False
    rate_limit_qa_per_minute: int = 30
    rate_limit_recommend_per_minute: int = 60

    @property
    def recipes_dir(self) -> Path:
        return self.data_dir / "recipes"

    @property
    def ontology_dir(self) -> Path:
        return self.data_dir / "ontology"

    @property
    def queue_dir(self) -> Path:
        return self.data_dir / "queue"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton settings instance."""
    return Settings()
