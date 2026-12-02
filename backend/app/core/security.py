"""Security primitives: Argon2id, JWT, RBAC, HMAC, payload hashing, prompt-injection guards."""

import hashlib
import hmac
import json
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import Settings, get_settings

_hasher = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)

_SECRET_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{10,}|ghp_[A-Za-z0-9]{10,}|Bearer\s+[A-Za-z0-9._-]+)",
    re.IGNORECASE,
)


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against its Argon2id hash."""
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def create_access_token(
    user_id: UUID,
    role: str,
    settings: Settings | None = None,
) -> str:
    """Create a short-lived HS256 JWT access token."""
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=cfg.jwt_access_ttl_min)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm="HS256")


def create_refresh_token(
    user_id: UUID,
    role: str,
    settings: Settings | None = None,
) -> str:
    """Create a refresh JWT token."""
    cfg = settings or get_settings()
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "refresh",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=cfg.jwt_refresh_ttl_days)).timestamp()),
    }
    return jwt.encode(payload, cfg.jwt_secret, algorithm="HS256")


def decode_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    """Decode and validate a JWT token."""
    cfg = settings or get_settings()
    try:
        return jwt.decode(token, cfg.jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc


def get_current_user_claims(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """FastAPI dependency extracting validated access token claims."""
    if creds is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    claims = decode_token(creds.credentials, settings)
    if claims.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token required",
        )
    return claims


def require_role(*allowed_roles: str):
    """Return a FastAPI dependency enforcing RBAC roles."""

    def _checker(claims: dict[str, Any] = Depends(get_current_user_claims)) -> dict[str, Any]:
        if claims.get("role") not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )
        return claims

    return _checker


def canonical_payload_hash(payload: dict[str, Any]) -> str:
    """Compute deterministic SHA-256 hash over canonical JSON for approval integrity."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def sign_hmac(secret: str, timestamp: int, raw_body: bytes) -> str:
    """Sign outbound webhook payload with timestamp replay protection."""
    msg = f"{timestamp}.".encode("utf-8") + raw_body
    return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def verify_hmac(
    secret: str,
    timestamp_str: str | None,
    signature: str | None,
    raw_body: bytes,
    max_skew_s: int = 300,
) -> bool:
    """Verify inbound HMAC-SHA256 signature and replay window."""
    if not timestamp_str or not signature:
        return False
    try:
        ts = int(timestamp_str)
    except ValueError:
        return False
    if abs(int(time.time()) - ts) > max_skew_s:
        return False
    expected = sign_hmac(secret, ts, raw_body)
    return hmac.compare_digest(expected, signature)


def wrap_untrusted_data(content: str, source: str = "external") -> str:
    """Wrap external content in <untrusted_data> delimiters to mitigate prompt injection."""
    sanitized = content.replace("</untrusted_data>", "&lt;/untrusted_data&gt;")
    return f'<untrusted_data source="{source}">\n{sanitized}\n</untrusted_data>'


def redact_secrets(text: str) -> str:
    """Redact common token/key patterns before logging."""
    return _SECRET_PATTERN.sub("[REDACTED]", text)


def encrypt_secret(plaintext: str, key: str) -> str:
    """Encrypt an integration credential using Fernet."""
    fernet = Fernet(key.encode("utf-8"))
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, key: str) -> str:
    """Decrypt an integration credential using Fernet."""
    fernet = Fernet(key.encode("utf-8"))
    return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
