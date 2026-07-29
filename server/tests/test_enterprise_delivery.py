import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.config import Settings
from app.services.about import build_about_info

REPO_ROOT = Path(__file__).parents[2]


def test_about_api_defaults_to_perpetual_license(client, auth_headers) -> None:
    unauthorized = client.get("/api/system/about")
    assert unauthorized.status_code == 401

    response = client.get("/api/system/about", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["version"] == "0.8.0"
    assert body["build_time"] == "local-development"
    assert body["license"] == {
        "licensee": "Yenz Studio Community",
        "status": "PERPETUAL",
        "permanent": True,
        "expires_at": None,
        "days_remaining": None,
        "message": "永久有效",
    }


@pytest.mark.parametrize(
    ("expiry", "expected_status", "expected_days"),
    [
        ("2026-09-01T00:00:00Z", "VALID", 62),
        ("2026-07-20T00:00:00+00:00", "EXPIRING", 19),
        ("2026-06-30T23:59:59Z", "EXPIRED", 0),
    ],
)
def test_license_expiry_status_is_deterministic(
    expiry: str, expected_status: str, expected_days: int
) -> None:
    info = build_about_info(
        Settings(
            app_version="9.9.9",
            build_time="2026-07-01T00:00:00Z",
            licensee="企业演示租户",
            license_expires_at=expiry,
        ),
        now=datetime(2026, 7, 1, tzinfo=timezone.utc),
    )

    assert info["version"] == "9.9.9"
    assert info["license"]["status"] == expected_status
    assert info["license"]["days_remaining"] == expected_days
    assert info["license"]["permanent"] is False


def test_invalid_license_expiry_is_visible_not_silently_perpetual() -> None:
    info = build_about_info(
        Settings(license_expires_at="not-a-date"),
        now=datetime(2026, 7, 1, tzinfo=timezone.utc),
    )

    assert info["license"]["status"] == "CONFIG_ERROR"
    assert info["license"]["expires_at"] == "not-a-date"


def test_offline_bundle_sources_and_validation_script() -> None:
    result = subprocess.run(
        ["bash", "scripts/export-offline-bundle.sh", "--check"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    assert "检查通过" in result.stdout
    compose = (REPO_ROOT / "offline/docker-compose.offline.yml").read_text()
    installer = (REPO_ROOT / "offline/install-offline.sh").read_text()
    deployment_doc = (REPO_ROOT / "docs/deployment.md").read_text()
    assert "yenz-studio/api:${APP_VERSION:-0.8.0}" in compose
    assert "shasum -a 256 -c SHA256SUMS" in installer
    assert "alembic" in installer.lower()
    assert "环境变量完整清单" in deployment_doc
