import pytest

from app.services.security import mask_sensitive, restricted_transform, validate_outbound_url


def test_sensitive_values_are_masked() -> None:
    masked = mask_sensitive(
        {"api_key": "secret", "message": "Authorization: Bearer abcdefghijklmnop"}
    )
    assert masked["api_key"] == "••••••••"
    assert "abcdefghijklmnop" not in masked["message"]


def test_transform_language_and_ssrf_guards() -> None:
    assert restricted_transform("upper($.name)", {"name": "yenz"}) == "YENZ"
    with pytest.raises(ValueError):
        restricted_transform("__import__('os').system('id')", {})
    with pytest.raises(ValueError):
        validate_outbound_url("http://169.254.169.254/latest/meta-data")
