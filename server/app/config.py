from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(Path(__file__).parents[2] / ".env", Path(__file__).parents[1] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_version: str = "0.8.0"
    build_time: str = "local-development"
    licensee: str = "Yenz Studio Community"
    license_expires_at: str = ""
    secret_key: str = "yenz-dev-only-change-me"
    database_url: str = "sqlite:///./storage/yenz.db"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: str = "http://localhost:3000"
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-v4-pro"
    deepseek_fast_model: str = "deepseek-v4-flash"
    deepseek_timeout_seconds: float = 120.0
    modeling_pass_timeout_seconds: float = 300.0
    max_upload_mb: int = 20
    workspace_rate_limit_per_minute: int = 120
    encryption_key: str = ""
    storage_dir: str = "./storage"

    @property
    def cors_origin_list(self) -> List[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
