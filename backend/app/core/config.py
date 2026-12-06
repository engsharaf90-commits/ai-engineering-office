"""Central application settings, loaded from environment variables (.env)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(REPO_ROOT / ".env", ".env"), extra="ignore")

    app_name: str = "AI ENGINEERING OFFICE"
    environment: str = "development"  # development | test | production
    debug: bool = False

    # --- Database / cache ---
    database_url: str = "postgresql+psycopg://aioffice:aioffice@localhost:5432/aioffice"
    redis_url: str = "redis://localhost:6379/0"

    # --- Security ---
    secret_key: str = Field(default="change-me-in-production-please-32+chars", min_length=16)
    # Fernet key (urlsafe base64, 32 bytes) used to encrypt integration credentials at rest.
    credentials_encryption_key: str | None = None
    access_token_minutes: int = 60 * 12
    cors_origins: str = "http://localhost:3000"
    bootstrap_ceo_email: str = "ceo@office.local"
    bootstrap_ceo_password: str | None = None  # if unset a random one is generated and printed once

    # --- AI engine (Claude Agent SDK) ---
    anthropic_api_key: str | None = None
    claude_code_oauth_token: str | None = None  # free: Claude plan sign-in token from `python -m app.cli claude-token`
    ai_engine: str = "auto"  # auto | claude_agent_sdk | disabled
    model_high: str = "claude-opus-5-5"      # complex engineering, management, review
    model_balanced: str = "claude-sonnet-5-5"  # standard professional work
    model_low: str = "claude-haiku-5-5"      # classification, summaries, routine ops
    agent_max_turns: int = 30
    agent_task_budget_usd: float = 2.0      # per agent run hard cap (SDK max_budget_usd)
    daily_budget_usd: float = 50.0          # office-wide daily cap; runs are refused beyond it
    max_concurrent_agent_runs: int = 3
    agent_run_retries: int = 2
    agent_rate_limit_per_minute: int = 20

    # --- Files ---
    storage_backend: str = "local"  # local | s3
    storage_dir: Path = REPO_ROOT / "storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    max_upload_mb: int = 50

    # --- Knowledge base ---
    embedding_provider: str = "hash"  # hash (local, offline) | voyage
    voyage_api_key: str | None = None
    embedding_dim: int = 384

    # --- Scheduling ---
    default_timezone: str = "Asia/Dubai"
    scheduler_enabled: bool = True

    # --- Integrations (all optional; missing => adapter reports not_configured / demo) ---
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str = "http://localhost:3000/api/integrations/google/callback"
    linkedin_client_id: str | None = None
    linkedin_client_secret: str | None = None
    facebook_app_id: str | None = None
    facebook_app_secret: str | None = None
    aps_client_id: str | None = None
    aps_client_secret: str | None = None
    enable_demo_adapters: bool = True

    def production_problems(self) -> list[str]:
        """Settings that are unsafe outside local development."""
        problems = []
        if self.secret_key.startswith("change-me") or self.secret_key.startswith("dev-secret") or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be a random value of at least 32 characters")
        if self.bootstrap_ceo_password in ("ChangeMe!2026", "change-me"):
            problems.append("BOOTSTRAP_CEO_PASSWORD is still the example value")
        if "*" in self.cors_origins:
            problems.append("CORS_ORIGINS must list explicit origins")
        return problems

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
