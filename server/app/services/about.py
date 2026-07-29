from datetime import datetime, timezone
from typing import Any, Dict, Optional

from app.config import Settings


def _parse_expiry(value: str) -> Optional[datetime]:
    normalized = value.strip()
    if not normalized:
        return None
    if normalized.endswith("Z"):
        normalized = f"{normalized[:-1]}+00:00"
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def build_about_info(
    settings: Settings, *, now: Optional[datetime] = None
) -> Dict[str, Any]:
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    try:
        expires_at = _parse_expiry(settings.license_expires_at)
    except ValueError:
        return {
            "version": settings.app_version,
            "build_time": settings.build_time,
            "license": {
                "licensee": settings.licensee,
                "status": "CONFIG_ERROR",
                "permanent": False,
                "expires_at": settings.license_expires_at,
                "days_remaining": None,
                "message": "License 到期时间配置无效，请检查 LICENSE_EXPIRES_AT",
            },
        }

    if expires_at is None:
        license_info = {
            "licensee": settings.licensee,
            "status": "PERPETUAL",
            "permanent": True,
            "expires_at": None,
            "days_remaining": None,
            "message": "永久有效",
        }
    else:
        remaining_seconds = (expires_at - current).total_seconds()
        days_remaining = max(0, int(remaining_seconds // 86400))
        if remaining_seconds < 0:
            status = "EXPIRED"
            message = f"License 已于 {expires_at.date().isoformat()} 到期"
        elif remaining_seconds <= 30 * 86400:
            status = "EXPIRING"
            message = f"License 将在 {days_remaining} 天内到期"
        else:
            status = "VALID"
            message = f"License 有效期至 {expires_at.date().isoformat()}"
        license_info = {
            "licensee": settings.licensee,
            "status": status,
            "permanent": False,
            "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
            "days_remaining": days_remaining,
            "message": message,
        }

    return {
        "version": settings.app_version,
        "build_time": settings.build_time,
        "license": license_info,
    }
