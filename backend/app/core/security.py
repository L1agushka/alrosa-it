"""
Безопасность: хеширование паролей, создание и валидация JWT.
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from .config import settings


pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ─────────────── Пароли ───────────────
def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ─────────────── JWT ───────────────
def create_access_token(subject: int, auth_version: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.access_token_expire_minutes
    )
    payload: dict[str, Any] = {
        "sub": str(subject),
        "exp": expire,
        "type": "access",
        "ver": auth_version,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def create_refresh_token(subject: int, auth_version: int) -> str:
    expire = datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)
    payload = {
        "sub": str(subject),
        "exp": expire,
        "type": "refresh",
        "ver": auth_version,
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)


def decode_token(token: str) -> dict:
    """Декодирует JWT. Бросает JWTError при невалидности."""
    return jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])


def session_claims(token: str, token_type: str) -> tuple[int, int]:
    payload = decode_token(token)
    if payload.get("type") != token_type:
        raise JWTError("Unexpected token type")
    subject = payload.get("sub")
    version = payload.get("ver", 0)
    if not isinstance(subject, str) or not subject.isascii() or not subject.isdecimal() or len(subject) > 10:
        raise JWTError("Invalid subject")
    user_id = int(subject)
    if not 0 < user_id <= 2_147_483_647 or type(version) is not int or version < 0:
        raise JWTError("Invalid session")
    return user_id, version
