"""Password hashing (scrypt) and HS256 JWTs using only the standard library (no third-party crypto dependency)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1
MIN_PASSWORD_LENGTH = 12


class TokenError(Exception):
    pass


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def validate_password_strength(pw: str) -> str | None:
    """Return an error message or None. Deliberately simple: length + not trivially repetitive."""
    if len(pw) < MIN_PASSWORD_LENGTH:
        return f"password must be at least {MIN_PASSWORD_LENGTH} characters"
    if len(set(pw)) < 5:
        return "password is too repetitive"
    return None


def hash_password(pw: str, *, n: int = SCRYPT_N, r: int = SCRYPT_R, p: int = SCRYPT_P) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=2**27)
    return f"scrypt${n}${r}${p}${_b64e(salt)}${_b64e(dk)}"


def verify_password(pw: str, stored: str) -> bool:
    """Constant-time verification. Malformed hashes verify as False (never raise)."""
    try:
        scheme, n, r, p, salt, dk = stored.split("$")
        if scheme != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode("utf-8"), salt=_b64d(salt), n=int(n), r=int(r), p=int(p), dklen=32, maxmem=2**27)
        return hmac.compare_digest(calc, _b64d(dk))
    except Exception:
        return False


def create_token(claims: dict[str, Any], secret: str, ttl_seconds: int, now: float | None = None) -> str:
    t = int(now if now is not None else time.time())
    body = {**claims, "iat": t, "exp": t + ttl_seconds, "jti": secrets.token_urlsafe(12)}
    head = _b64e(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64e(json.dumps(body, separators=(",", ":"), sort_keys=True).encode())
    sig = hmac.new(secret.encode(), f"{head}.{payload}".encode(), hashlib.sha256).digest()
    return f"{head}.{payload}.{_b64e(sig)}"


def decode_token(token: str, secret: str, now: float | None = None) -> dict[str, Any]:
    try:
        head_s, payload_s, sig_s = token.split(".")
        head = json.loads(_b64d(head_s))
    except Exception as e:
        raise TokenError("malformed token") from e
    if head.get("alg") != "HS256":  # rejects alg=none and algorithm-confusion attempts
        raise TokenError("unsupported algorithm")
    expected = hmac.new(secret.encode(), f"{head_s}.{payload_s}".encode(), hashlib.sha256).digest()
    try:
        ok = hmac.compare_digest(expected, _b64d(sig_s))
    except Exception as e:
        raise TokenError("malformed signature") from e
    if not ok:
        raise TokenError("bad signature")
    try:
        claims = json.loads(_b64d(payload_s))
    except Exception as e:
        raise TokenError("malformed payload") from e
    if int(claims.get("exp", 0)) <= int(now if now is not None else time.time()):
        raise TokenError("token expired")
    return claims
