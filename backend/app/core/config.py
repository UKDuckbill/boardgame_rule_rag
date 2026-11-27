from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_LOCAL_INTERNAL_TOKEN = "dev-local-internal-token-change-me"
DEFAULT_LOCAL_AUTH_SECRET = "dev-local-auth-session-secret-change-me"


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
    llm_qa_model: str = "claude-haiku-5-5"
    llm_ingest_model: str = "claude-haiku-5-5"
    llm_ingest_escalation_model: str = "claude-sonnet-5-5"
    llm_qa_max_input_tokens: int = Field(default=5000, ge=500, le=5000)
    llm_qa_max_output_tokens: int = Field(default=1500, ge=200, le=1500)
    llm_ingest_max_input_tokens: int = Field(default=120000, ge=1000)
    llm_ingest_max_output_tokens: int = Field(default=8192, ge=500)
    llm_usd_to_krw: float = 1400.0

    # Server-configurable daily KST tier quotas (spec §7.1, §7.5)
    quota_member_qa: int = Field(default=10, ge=0)
    quota_member_upload: int = Field(default=1, ge=0)
    quota_supporter_1_qa: int = Field(default=25, ge=0)
    quota_supporter_1_upload: int = Field(default=1, ge=0)
    quota_supporter_2_qa: int = Field(default=40, ge=0)
    quota_supporter_2_upload: int = Field(default=3, ge=0)
    qa_judge_fail_refund_daily_cap: int = Field(default=5, ge=0)

    # Auth, Tier Quotas (KST daily reset), Ads & Admin controls
    ads_enabled: bool = False
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: str | None = None
    google_oauth_redirect_uri: str = "http://localhost:8000/api/v1/auth/google/callback"
    frontend_base_url: str = "http://localhost:3000"
    auth_session_secret: str = DEFAULT_LOCAL_AUTH_SECRET
    auth_session_cookie_name: str = "bg_session"
    auth_session_cookie_domain: str | None = None
    auth_session_cookie_samesite: Literal["lax", "none"] = "lax"
    auth_session_ttl_seconds: int = Field(default=60 * 60 * 24 * 30, ge=300)
    admin_emails: list[str] = Field(default_factory=list)

    @property
    def recipes_dir(self) -> Path:
        return self.data_dir / "recipes"

    @property
    def ontology_dir(self) -> Path:
        return self.data_dir / "ontology"

    @property
    def queue_dir(self) -> Path:
        return self.data_dir / "queue"

    @property
    def expansions_dir(self) -> Path:
        return self.data_dir / "expansions"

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
        if self.app_env not in {"local", "test"} and (
            not self.auth_session_secret.strip()
            or self.auth_session_secret == DEFAULT_LOCAL_AUTH_SECRET
        ):
            raise ValueError(
                "AUTH_SESSION_SECRET must be set to a non-default secret outside local/test"
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton settings instance."""
    return Settings()
