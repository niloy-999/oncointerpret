from __future__ import annotations

import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ONCO_", env_file=".env", extra="ignore")

    environment: str = "dev"  # dev | prod
    database_url: str = "sqlite:///./oncointerpret.db"
    secret_key: str = ""
    access_token_minutes: int = 60
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    storage_dir: Path = Path("./data/storage")
    storage_backend: str = "auto"  # auto (db_mirror on PostgreSQL, local otherwise) | local | db_mirror: also keep every stored file in the database so it survives disk loss
    max_upload_bytes: int = 200 * 1024 * 1024
    job_backend: str = "inline"  # inline (thread pool) | rq (Redis worker)
    redis_url: str = "redis://localhost:6379/0"
    datasets_dir: Path = REPO_ROOT / "datasets" / "synthetic"
    org_name: str = "Your Organization"
    org_tagline: str = "Research genomics workspace"
    login_rate_per_minute: int = 10
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    synthetic_mode: bool = False
    signup_enabled: bool = True  # self-registration; every account still needs administrator approval
    signup_rate_per_hour: int = 5  # per IP address

    @model_validator(mode="after")
    def _secrets(self) -> "Settings":
        if not self.secret_key:
            if self.environment == "dev":
                self.secret_key = secrets.token_urlsafe(48)  # per-process: tokens do not survive restart (dev only)
            else:
                raise ValueError("ONCO_SECRET_KEY must be set when ONCO_ENVIRONMENT != 'dev'")
        elif len(self.secret_key) < 32:
            raise ValueError("ONCO_SECRET_KEY must be at least 32 characters")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
