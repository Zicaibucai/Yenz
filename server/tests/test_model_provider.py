import os

import pytest

from app.config import get_settings
from app.services.model_provider import (
    DeepSeekProvider,
    OpenAICompatibleProvider,
    build_provider,
)

LIVE_KEY = os.environ.get("LLM_API_KEY") or os.environ.get("DEEPSEEK_API_KEY") or ""

requires_live_key = pytest.mark.skipif(
    not LIVE_KEY,
    reason="需要真实 LLM_API_KEY / DEEPSEEK_API_KEY 才能运行集成测试",
)


@requires_live_key
@pytest.mark.asyncio
async def test_deepseek_live_connection_contract() -> None:
    provider = DeepSeekProvider()
    try:
        result = await provider.test_connection()
    finally:
        await provider.aclose()
    assert result["success"] is True
    assert result["provider"] == "deepseek"
    assert result["model"] == provider.settings.resolved_llm_model
    assert result["latency_ms"] > 0
    assert "api_key" not in result


def test_build_provider_supports_openai_compatible_kinds() -> None:
    for kind in ("deepseek", "openai", "qwen", "ollama", "custom"):
        provider = build_provider(
            provider=kind,
            api_key="test-key",
            base_url="http://localhost:9/v1",
            model="m-large",
            fast_model="m-small",
        )
        assert provider.name == kind
        assert provider._model(fast=False) == "m-large"
        assert provider._model(fast=True) == "m-small"


def test_ollama_provider_works_without_api_key() -> None:
    provider = build_provider(
        provider="ollama",
        api_key=None,
        base_url="http://localhost:11434/v1",
        model="qwen3:32b",
        fast_model="qwen3:8b",
    )
    assert provider.name == "ollama"


def test_openai_compatible_provider_requires_key() -> None:
    settings = get_settings().model_copy(
        update={"llm_api_key": "", "deepseek_api_key": ""}
    )
    with pytest.raises(Exception) as excinfo:
        OpenAICompatibleProvider(settings, provider="openai")
    assert "API Key" in str(excinfo.value)
