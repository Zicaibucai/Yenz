import pytest

from app.services.model_provider import DeepSeekProvider


@pytest.mark.asyncio
async def test_deepseek_live_connection_contract() -> None:
    provider = DeepSeekProvider()
    try:
        result = await provider.test_connection()
    finally:
        await provider.aclose()
    assert result["success"] is True
    assert result["provider"] == "deepseek"
    assert result["model"] == provider.settings.deepseek_model
    assert result["latency_ms"] > 0
    assert "api_key" not in result
