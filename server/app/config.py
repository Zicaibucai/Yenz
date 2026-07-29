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
    app_version: str = "0.9.0"
    build_time: str = "local-development"
    licensee: str = "Yenz Studio Community"
    license_expires_at: str = ""
    secret_key: str = "yenz-dev-only-change-me"
    database_url: str = "sqlite:///./storage/yenz.db"
    redis_url: str = "redis://localhost:6379/0"
    cors_origins: str = "http://localhost:3000"
    # Default (environment) model provider. Any OpenAI-compatible endpoint works:
    # DeepSeek, OpenAI, Qwen (DashScope compatible mode), Ollama, vLLM, etc.
    llm_provider: str = "deepseek"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.deepseek.com"
    llm_model: str = "deepseek-v4-pro"
    llm_fast_model: str = "deepseek-v4-flash"
    llm_timeout_seconds: float = 120.0
    # Legacy DeepSeek-only variables, still honored as fallback.
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-v4-pro"
    deepseek_fast_model: str = "deepseek-v4-flash"
    deepseek_timeout_seconds: float = 120.0
    # Optional embedding endpoint (OpenAI-compatible). When empty, knowledge
    # retrieval honestly falls back to deterministic term scoring.
    embedding_api_key: str = ""
    embedding_base_url: str = ""
    embedding_model: str = ""
    # Optional dedicated worker. When disabled (default), background jobs such as
    # document modeling run in-process as before.
    worker_enabled: bool = False
    modeling_pass_timeout_seconds: float = 300.0
    max_upload_mb: int = 20
    workspace_rate_limit_per_minute: int = 120
    encryption_key: str = ""
    storage_dir: str = "./storage"
    # Demo seed account (demo@yenz.ai / Yenz123!) is created in development and
    # test environments only; production deployments must not carry known
    # credentials.
    seed_demo_data: bool = True

    @property
    def cors_origin_list(self) -> List[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def resolved_llm_api_key(self) -> str:
        return self.llm_api_key or self.deepseek_api_key

    @property
    def resolved_llm_base_url(self) -> str:
        return self.llm_base_url if self.llm_api_key else self.deepseek_base_url

    @property
    def resolved_llm_model(self) -> str:
        return self.llm_model if self.llm_api_key else self.deepseek_model

    @property
    def resolved_llm_fast_model(self) -> str:
        return self.llm_fast_model if self.llm_api_key else self.deepseek_fast_model

    @property
    def resolved_llm_timeout_seconds(self) -> float:
        return self.llm_timeout_seconds if self.llm_api_key else self.deepseek_timeout_seconds

    @property
    def resolved_llm_provider(self) -> str:
        return self.llm_provider if self.llm_api_key else "deepseek"

    @property
    def demo_seed_allowed(self) -> bool:
        return self.seed_demo_data and self.app_env.lower() not in {"production", "prod"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
