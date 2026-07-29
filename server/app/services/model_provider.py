import asyncio
import json
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any, Dict, List, Optional, Type

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings

# Provider kinds accepted in workspace provider records. All of them speak the
# OpenAI-compatible chat completions protocol; "custom" covers self-hosted
# gateways such as vLLM or one-api.
PROVIDER_KINDS = {"deepseek", "openai", "qwen", "ollama", "custom"}

# Templates surfaced by the settings UI (Coze-style quick setup).
PROVIDER_TEMPLATES: List[Dict[str, Any]] = [
    {
        "provider": "deepseek",
        "display_name": "DeepSeek",
        "base_url": "https://api.deepseek.com",
        "model": "deepseek-v4-pro",
        "fast_model": "deepseek-v4-flash",
    },
    {
        "provider": "openai",
        "display_name": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-5.2",
        "fast_model": "gpt-5-mini",
    },
    {
        "provider": "qwen",
        "display_name": "通义千问 Qwen",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "model": "qwen3-max",
        "fast_model": "qwen-flash",
    },
    {
        "provider": "ollama",
        "display_name": "Ollama（本地）",
        "base_url": "http://localhost:11434/v1",
        "model": "qwen3:32b",
        "fast_model": "qwen3:8b",
    },
]


class ProviderError(RuntimeError):
    def __init__(self, message: str, category: str = "provider_error"):
        super().__init__(message)
        self.category = category


class ModelProvider(ABC):
    name: str = "unknown"

    async def aclose(self) -> None:
        """Release provider-owned network resources."""
        return None

    @abstractmethod
    async def chat(self, messages: List[Dict[str, str]], *, fast: bool = False) -> str:
        raise NotImplementedError

    @abstractmethod
    async def structured_output(
        self,
        messages: List[Dict[str, str]],
        schema: Type[BaseModel],
        *,
        fast: bool = False,
    ) -> BaseModel:
        raise NotImplementedError

    @abstractmethod
    async def stream(
        self, messages: List[Dict[str, str]], *, fast: bool = False
    ) -> AsyncIterator[str]:
        raise NotImplementedError

    @abstractmethod
    async def test_connection(self) -> Dict[str, Any]:
        raise NotImplementedError


class OpenAICompatibleProvider(ModelProvider):
    """Chat provider for any OpenAI-compatible endpoint.

    Covers DeepSeek, OpenAI, Qwen (DashScope compatible mode), Ollama and
    self-hosted gateways. Behavior that differs per vendor is confined to
    configuration (base_url / model names), not code branches.
    """

    def __init__(
        self,
        settings: Optional[Settings] = None,
        *,
        provider: str = "deepseek",
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        fast_model: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
    ):
        self.settings = settings or get_settings()
        self.name = provider
        resolved_key = api_key if api_key is not None else self.settings.resolved_llm_api_key
        if not resolved_key and provider != "ollama":
            raise ProviderError(f"未配置 {provider} 的 API Key", "configuration")
        # Ollama and most local gateways ignore the key but the SDK requires one.
        self.client = AsyncOpenAI(
            api_key=resolved_key or "ollama",
            base_url=base_url or self.settings.resolved_llm_base_url,
            timeout=timeout_seconds or self.settings.resolved_llm_timeout_seconds,
            max_retries=0,
        )
        self._default_model = model or self.settings.resolved_llm_model
        self._default_fast_model = fast_model or self.settings.resolved_llm_fast_model

    def _model(self, fast: bool) -> str:
        return self._default_fast_model if fast else self._default_model

    async def aclose(self) -> None:
        await self.client.close()

    async def _with_retry(self, call: Any) -> Any:
        last_error: Optional[Exception] = None
        for attempt in range(3):
            try:
                return await call()
            except Exception as exc:  # provider SDK error types vary across versions
                last_error = exc
                if attempt < 2:
                    await asyncio.sleep(0.25 * (2**attempt))
        raise ProviderError(f"模型调用失败: {type(last_error).__name__}", "upstream")

    async def chat(self, messages: List[Dict[str, str]], *, fast: bool = False) -> str:
        async def call() -> Any:
            return await self.client.chat.completions.create(
                model=self._model(fast), messages=messages, temperature=0.2
            )

        response = await self._with_retry(call)
        return response.choices[0].message.content or ""

    async def structured_output(
        self,
        messages: List[Dict[str, str]],
        schema: Type[BaseModel],
        *,
        fast: bool = False,
    ) -> BaseModel:
        schema_text = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        prepared = [
            {
                "role": "system",
                "content": (
                    "你是 Yenz Studio 的结构化生成器。只输出JSON，不得输出Markdown。"
                    f"目标 JSON Schema: {schema_text}"
                ),
            },
            *messages,
        ]
        last_error = "未知错误"
        for _repair_attempt in range(3):

            async def call() -> Any:
                return await self.client.chat.completions.create(
                    model=self._model(fast),
                    messages=prepared,
                    temperature=0.1,
                    response_format={"type": "json_object"},
                )

            response = await self._with_retry(call)
            content = response.choices[0].message.content or "{}"
            try:
                return schema.model_validate_json(content)
            except ValidationError as exc:
                last_error = str(exc)
                prepared.append({"role": "assistant", "content": content[:4000]})
                prepared.append(
                    {
                        "role": "user",
                        "content": f"输出不合法，请修复并只输出JSON。校验错误: {last_error[:1000]}",
                    }
                )
        raise ProviderError(f"模型连续返回非法结构: {last_error[:300]}", "invalid_output")

    async def stream(
        self, messages: List[Dict[str, str]], *, fast: bool = False
    ) -> AsyncIterator[str]:
        stream = await self.client.chat.completions.create(
            model=self._model(fast), messages=messages, stream=True
        )
        async for chunk in stream:
            content = chunk.choices[0].delta.content
            if content:
                yield content

    async def test_connection(self) -> Dict[str, Any]:
        started = time.perf_counter()
        await self.chat([{"role": "user", "content": "仅回复 ok"}], fast=False)
        return {
            "success": True,
            "provider": self.name,
            "model": self._default_model,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "message": "连接成功",
        }


class DeepSeekProvider(OpenAICompatibleProvider):
    """Backward-compatible alias: the platform started DeepSeek-only."""

    def __init__(self, settings: Optional[Settings] = None):
        super().__init__(settings, provider="deepseek")


def build_provider(
    *,
    provider: str,
    api_key: Optional[str],
    base_url: Optional[str],
    model: Optional[str],
    fast_model: Optional[str],
    timeout_seconds: Optional[float] = None,
) -> ModelProvider:
    kind = provider if provider in PROVIDER_KINDS else "custom"
    return OpenAICompatibleProvider(
        provider=kind,
        api_key=api_key,
        base_url=base_url,
        model=model,
        fast_model=fast_model,
        timeout_seconds=timeout_seconds,
    )


def get_model_provider(settings: Optional[Settings] = None) -> ModelProvider:
    settings = settings or get_settings()
    return OpenAICompatibleProvider(settings, provider=settings.resolved_llm_provider)


def get_workspace_model_provider(db: Any, workspace_id: str) -> ModelProvider:
    from sqlalchemy import select

    from app.models import ModelProviderRecord

    record = db.scalar(
        select(ModelProviderRecord).where(
            ModelProviderRecord.workspace_id == workspace_id,
            ModelProviderRecord.is_active.is_(True),
            ModelProviderRecord.deleted_at.is_(None),
        )
    )
    if not record:
        return get_model_provider()
    return model_provider_from_record(record)


def model_provider_from_record(record: Any) -> ModelProvider:
    from app.services.security import decrypt_secret

    if not record.encrypted_api_key and getattr(record, "provider", "deepseek") != "ollama":
        return get_model_provider()
    api_key = decrypt_secret(record.encrypted_api_key) if record.encrypted_api_key else None
    return build_provider(
        provider=getattr(record, "provider", "deepseek"),
        api_key=api_key,
        base_url=record.base_url,
        model=record.model,
        fast_model=record.fast_model,
    )


def get_environment_model_provider(
    db: Any, workspace_id: str, environment_id: Optional[str]
) -> ModelProvider:
    if not environment_id:
        return get_workspace_model_provider(db, workspace_id)
    from app.models import Environment, ModelProviderRecord

    environment = db.get(Environment, environment_id)
    if not environment or environment.status != "ACTIVE":
        return get_workspace_model_provider(db, workspace_id)
    if environment.model_provider_mode == "CUSTOM" and environment.model_provider_id:
        record = db.get(ModelProviderRecord, environment.model_provider_id)
        if (
            record
            and record.workspace_id == workspace_id
            and record.is_active
            and record.deleted_at is None
        ):
            return model_provider_from_record(record)
    return get_workspace_model_provider(db, workspace_id)


# --- Embeddings (optional; knowledge retrieval degrades honestly without one) ---


def embedding_configured(settings: Optional[Settings] = None) -> bool:
    settings = settings or get_settings()
    return bool(settings.embedding_base_url and settings.embedding_model)


async def embed_texts(
    texts: List[str], settings: Optional[Settings] = None
) -> List[List[float]]:
    """Embed texts via an OpenAI-compatible embeddings endpoint.

    Raises ProviderError when embeddings are not configured or the call fails;
    callers fall back to deterministic term scoring in that case.
    """
    settings = settings or get_settings()
    if not embedding_configured(settings):
        raise ProviderError("未配置 Embedding 服务（EMBEDDING_BASE_URL/EMBEDDING_MODEL）", "configuration")
    client = AsyncOpenAI(
        api_key=settings.embedding_api_key or settings.resolved_llm_api_key or "none",
        base_url=settings.embedding_base_url,
        timeout=60.0,
        max_retries=0,
    )
    try:
        response = await client.embeddings.create(
            model=settings.embedding_model, input=texts
        )
    except Exception as exc:
        await client.close()
        raise ProviderError(f"Embedding 调用失败: {type(exc).__name__}", "upstream") from exc
    await client.close()
    return [list(item.embedding) for item in response.data]


def cosine_similarity(left: List[float], right: List[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right))
    norm_left = sum(a * a for a in left) ** 0.5
    norm_right = sum(b * b for b in right) ** 0.5
    if not norm_left or not norm_right:
        return 0.0
    return dot / (norm_left * norm_right)
