import asyncio
import json
import time
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any, Dict, List, Optional, Type

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from app.config import Settings, get_settings


class ProviderError(RuntimeError):
    def __init__(self, message: str, category: str = "provider_error"):
        super().__init__(message)
        self.category = category


class ModelProvider(ABC):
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


class DeepSeekProvider(ModelProvider):
    def __init__(self, settings: Optional[Settings] = None):
        self.settings = settings or get_settings()
        if not self.settings.deepseek_api_key:
            raise ProviderError("未配置 DEEPSEEK_API_KEY", "configuration")
        self.client = AsyncOpenAI(
            api_key=self.settings.deepseek_api_key,
            base_url=self.settings.deepseek_base_url,
            timeout=self.settings.deepseek_timeout_seconds,
            max_retries=0,
        )

    def _model(self, fast: bool) -> str:
        return self.settings.deepseek_fast_model if fast else self.settings.deepseek_model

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
            "provider": "deepseek",
            "model": self.settings.deepseek_model,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "message": "连接成功",
        }


def get_model_provider(settings: Optional[Settings] = None) -> ModelProvider:
    return DeepSeekProvider(settings or get_settings())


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

    if not record.encrypted_api_key:
        return get_model_provider()
    settings = get_settings().model_copy(
        update={
            "deepseek_api_key": decrypt_secret(record.encrypted_api_key),
            "deepseek_base_url": record.base_url,
            "deepseek_model": record.model,
            "deepseek_fast_model": record.fast_model,
        }
    )
    return DeepSeekProvider(settings)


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
