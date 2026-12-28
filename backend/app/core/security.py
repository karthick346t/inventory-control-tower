from collections import deque
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings

_hasher = PasswordHasher()
_dummy = _hasher.hash(token_urlsafe(32))


def password_matches(encoded: str | None, password: str) -> bool:
    valid_format = bool(encoded and encoded.startswith("$argon2id$"))
    try:
        verified = _hasher.verify(encoded if valid_format else _dummy, password)
        return valid_format and verified
    except (InvalidHashError, VerificationError):
        return False


class LoginLimiter:
    """Process-local sliding window per client address, with bounded memory."""

    def __init__(self) -> None:
        self._attempts: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, address: str) -> bool:
        with self._lock:
            now = monotonic()
            start = now - settings.login_window_seconds
            if len(self._attempts) >= 10000 and address not in self._attempts:
                self._attempts = {ip: hits for ip, hits in self._attempts.items() if hits[-1] > start}
                if len(self._attempts) >= 10000:
                    return False
            hits = self._attempts.setdefault(address, deque())
            while hits and hits[0] <= start:
                hits.popleft()
            if len(hits) >= settings.login_attempts:
                return False
            hits.append(now)
            return True


class SecurityConfigurationError(Exception):
    pass


def signing_key() -> bytes:
    key = settings.jwt_secret.get_secret_value().encode()
    if len(key) < 32:
        raise SecurityConfigurationError
    return key


type TokenKind = Literal["access", "refresh"]


def issue(subject: str, kind: TokenKind, csrf: str, issued: int, expires: int) -> str:
    return jwt.encode({
        "sub": subject, "kind": kind, "csrf": csrf, "jti": token_urlsafe(24),
        "iss": settings.jwt_issuer, "aud": settings.jwt_audience, "iat": issued, "exp": expires,
    }, signing_key(), algorithm="HS256")


def decode(token: str, kind: TokenKind) -> dict:
    claims = jwt.decode(
        token, signing_key(), algorithms=["HS256"], issuer=settings.jwt_issuer,
        audience=settings.jwt_audience, options={"require": ["sub", "kind", "csrf", "jti", "iat", "exp"]},
    )
    lifetime = settings.access_minutes * 60 if kind == "access" else settings.session_hours * 3600
    if claims["kind"] != kind or claims["exp"] - claims["iat"] > lifetime:
        raise jwt.InvalidTokenError
    return claims
