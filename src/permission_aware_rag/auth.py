"""Who is asking: a signed token, checked on every request.

Tokens are compact JWTs signed with HMAC-SHA256 (HS256) under `RAG_TOKEN_SECRET`, with the
person in `sub`, this service in `aud`, and an expiry. In production your identity provider
signs them (or a gateway in front of the API checks its own tokens and signs these); in the demo,
`rag token` and the demo sign-in sign them locally.

Everything fails closed: no secret configured, a missing or malformed token, a bad signature,
another audience, an expired token, an algorithm other than HS256. The person named in a valid
token is then resolved by the database, where an unknown person reads nothing.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any, cast

AUDIENCE = "permission-aware-rag"
MIN_SECRET_BYTES = 32
DEFAULT_TTL = 3600
LEEWAY = 30
"""Seconds of clock skew tolerated on `iat` and `exp`."""


class InvalidTokenError(ValueError):
    """The token does not prove who is asking."""


class MissingSecretError(RuntimeError):
    """`RAG_TOKEN_SECRET` is unset or too short: no token can be checked."""


def secret() -> bytes:
    """`RAG_TOKEN_SECRET`, at least 32 bytes."""
    value = os.environ.get("RAG_TOKEN_SECRET", "").encode()
    if len(value) < MIN_SECRET_BYTES:
        raise MissingSecretError(
            f"RAG_TOKEN_SECRET must hold at least {MIN_SECRET_BYTES} bytes; "
            "generate one with `openssl rand -hex 32`"
        )
    return value


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    try:
        return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (ValueError, TypeError) as error:
        raise InvalidTokenError("malformed token") from error


HEADER = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())


def _sign(signing_input: str, key: bytes) -> str:
    return _b64(hmac.new(key, signing_input.encode(), hashlib.sha256).digest())


def issue(user_id: str, key: bytes, *, ttl: int = DEFAULT_TTL, now: float | None = None) -> str:
    """A token naming `user_id`, valid for `ttl` seconds."""
    issued = int(time.time() if now is None else now)
    claims = {"sub": user_id, "aud": AUDIENCE, "iat": issued, "exp": issued + ttl}
    payload = _b64(json.dumps(claims, separators=(",", ":")).encode())
    return f"{HEADER}.{payload}.{_sign(f'{HEADER}.{payload}', key)}"


def verify(token: str, key: bytes, *, now: float | None = None) -> str:
    """The person a valid token names; raises `InvalidTokenError` otherwise."""
    parts = token.split(".")
    if len(parts) != 3:
        raise InvalidTokenError("malformed token")
    header, payload, signature = parts
    # The signature is checked before anything in the token is trusted, the header included.
    # Bytes, not str: `compare_digest` raises on non-ASCII text, which a token may carry.
    expected = _sign(f"{header}.{payload}", key).encode()
    if not hmac.compare_digest(signature.encode(), expected):
        raise InvalidTokenError("bad signature")
    try:
        head = json.loads(_unb64(header))
        claims = json.loads(_unb64(payload))
    except (ValueError, UnicodeDecodeError) as error:
        raise InvalidTokenError("malformed token") from error
    if not isinstance(head, dict) or cast(dict[str, Any], head).get("alg") != "HS256":
        raise InvalidTokenError("unsupported algorithm")
    if not isinstance(claims, dict):
        raise InvalidTokenError("malformed token")
    claims = cast(dict[str, Any], claims)
    current = time.time() if now is None else now
    sub, aud, iat, exp = (claims.get(name) for name in ("sub", "aud", "iat", "exp"))
    if aud != AUDIENCE:
        raise InvalidTokenError("wrong audience")
    if not all(isinstance(t, int) and not isinstance(t, bool) for t in (exp, iat)):
        raise InvalidTokenError("missing expiry")
    exp, iat = cast(int, exp), cast(int, iat)
    if exp < current - LEEWAY:
        raise InvalidTokenError("expired")
    if iat > current + LEEWAY:
        raise InvalidTokenError("issued in the future")
    if not isinstance(sub, str) or not sub:
        raise InvalidTokenError("no subject")
    return sub
