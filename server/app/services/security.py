import base64
import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict
from urllib.parse import urlparse

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet

from app.config import get_settings

password_hasher = PasswordHasher(time_cost=2, memory_cost=32768, parallelism=2)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_access_token(user_id: str, expires_hours: int = 12) -> str:
    settings = get_settings()
    payload = {
        "sub": user_id,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=expires_hours),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> Dict[str, Any]:
    return jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])


def _fernet() -> Fernet:
    settings = get_settings()
    source = settings.encryption_key or settings.secret_key
    key = base64.urlsafe_b64encode(hashlib.sha256(source.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_secret(value: str) -> bytes:
    return _fernet().encrypt(value.encode("utf-8"))


def decrypt_secret(value: bytes) -> str:
    return _fernet().decrypt(value).decode("utf-8")


SENSITIVE_PATTERNS = [
    re.compile(r"(?i)authorization\s*[:=]\s*(?:bearer\s+)?[a-z0-9._\-]+"),
    re.compile(r"(?i)(api[-_ ]?key|authorization|token|password)\s*[:=]\s*([^\s,;]+)"),
    re.compile(r"(?i)bearer\s+[a-z0-9._\-]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{12,}\b"),
]


def mask_sensitive(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: (
                "••••••••"
                if any(term in key.lower() for term in ("key", "token", "password", "secret"))
                else mask_sensitive(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [mask_sensitive(item) for item in value]
    if isinstance(value, str):
        masked = value
        for pattern in SENSITIVE_PATTERNS:
            masked = pattern.sub(
                lambda match: f"{match.group(1)}=••••••••"
                if match.lastindex and match.lastindex > 1
                else "Bearer ••••••••",
                masked,
            )
        return masked
    return value


def validate_outbound_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("HTTP 节点只允许 http/https 协议")
    host = (parsed.hostname or "").lower()
    blocked = {
        "localhost",
        "127.0.0.1",
        "::1",
        "0.0.0.0",
        "169.254.169.254",
        "metadata.google.internal",
    }
    if host in blocked or host.endswith(".local"):
        raise ValueError("HTTP 节点禁止访问本机、内网或云元数据地址")
    try:
        import ipaddress

        address = ipaddress.ip_address(host)
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
        ):
            raise ValueError("HTTP 节点禁止访问保留或内网 IP")
    except ValueError as exc:
        if "禁止" in str(exc):
            raise
        # A DNS name is checked again after resolution by the production sandbox adapter.


def restricted_transform(expression: str, context: Dict[str, Any]) -> Any:
    """Evaluate a tiny JSON-oriented expression language without eval/exec."""
    expression = expression.strip()
    if expression.startswith("$."):
        current: Any = context
        for part in expression[2:].split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current
    if expression.startswith("len(") and expression.endswith(")"):
        return len(restricted_transform(expression[4:-1], context) or [])
    if expression.startswith("upper(") and expression.endswith(")"):
        return str(restricted_transform(expression[6:-1], context) or "").upper()
    if expression.startswith("lower(") and expression.endswith(")"):
        return str(restricted_transform(expression[6:-1], context) or "").lower()
    if expression in {"true", "false"}:
        return expression == "true"
    if expression.replace(".", "", 1).isdigit():
        return float(expression) if "." in expression else int(expression)
    if (expression.startswith('"') and expression.endswith('"')) or (
        expression.startswith("'") and expression.endswith("'")
    ):
        return expression[1:-1]
    raise ValueError("表达式仅支持路径访问、len/upper/lower、数字、布尔值和字符串")
