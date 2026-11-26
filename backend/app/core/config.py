from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_LOCAL_INTERNAL_TOKEN = "dev-local-internal-token-change-me"


class Settings(BaseSettings):
    """Application settings loaded from environment or .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "production"
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"]
    )
    internal_api_token: str = DEFAULT_LOCAL_INTERNAL_TOKEN

    graph_backend: Literal["memory", "postgres"] = "memory"
    database_url: str = "postgresql://postgres:postgres@localhost:5432/boardgame"

    data_dir: Path = Path("data")
    prompts_dir: Path = Path("backend/prompts")

    qa_stream_timeout_seconds: int = 60
    queue_archive_retention_days: int = 7
    similarity_analogy_threshold: float = 0.72
    allow_realtime_cache_put: bool = False
    rate_limit_qa_per_minute: int = 5
    # Per-client limit for cheap lookups (slide anchors, rulebook resolve).
    rate_limit_lookup_per_minute: int = 60
    forwarded_allow_ips: str = "127.0.0.1"
    ingest_subagent_cmd: str | None = None

    # API-key LLM execution & hard token caps (spec §7.1, §8.2, §8.3)
    anthropic_api_key: str | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    llm_qa_model: str = "claude-haiku-4-5-20251001"
    llm_ingest_model: str = "claude-haiku-4-5-20251001"
    llm_escalation_model: str = "claude-sonnet-4-5-20250929"
    llm_qa_max_input_tokens: int = Field(default=5000, ge=500, le=5000)
    llm_qa_max_output_tokens: int = Field(default=1500, ge=200, le=1500)
    llm_ingest_max_input_tokens: int = Field(default=120000, ge=1000)
    llm_ingest_max_output_tokens: int = Field(default=8192, ge=500)
    llm_usd_to_krw: float = 1400.0

    @property
    def recipes_dir(self) -> Path:
        return self.data_dir / "recipes"

    @property
    def ontology_dir(self) -> Path:
        return self.data_dir / "ontology"

    @property
    def queue_dir(self) -> Path:
        return self.data_dir / "queue"

    @model_validator(mode="after")
    def _reject_default_internal_token_in_non_local(self) -> "Settings":
        if "*" in self.forwarded_allow_ips:
            raise ValueError("FORWARDED_ALLOW_IPS must name explicit proxy IPs/CIDRs, never '*'")
        if self.app_env != "local" and (
            not self.internal_api_token.strip()
            or self.internal_api_token == DEFAULT_LOCAL_INTERNAL_TOKEN
        ):
            raise ValueError(
                "INTERNAL_API_TOKEN must be set to a non-default secret when APP_ENV != 'local'"
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton settings instance."""
    return Settings()
