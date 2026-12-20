"""Tokens: only a token signed with the secret, for this service, still valid, names a person."""

from __future__ import annotations

import base64
import json

import pytest

from permission_aware_rag import auth

KEY = b"k" * 32
NOW = 1_800_000_000


def _part(data: dict[str, object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


def test_round_trip() -> None:
    assert auth.verify(auth.issue("bruno.leroy", KEY, now=NOW), KEY, now=NOW + 10) == "bruno.leroy"


def test_another_key_is_refused() -> None:
    token = auth.issue("bruno.leroy", b"x" * 32, now=NOW)
    with pytest.raises(auth.InvalidTokenError, match="signature"):
        auth.verify(token, KEY, now=NOW)


def test_a_changed_person_breaks_the_signature() -> None:
    header, _, signature = auth.issue("emma.petit", KEY, now=NOW).split(".")
    forged = _part({"sub": "helene.marchand", "aud": auth.AUDIENCE, "iat": NOW, "exp": NOW + 60})
    with pytest.raises(auth.InvalidTokenError, match="signature"):
        auth.verify(f"{header}.{forged}.{signature}", KEY, now=NOW)


def test_unsigned_token_is_refused() -> None:
    header = _part({"alg": "none", "typ": "JWT"})
    claims = _part({"sub": "helene.marchand", "aud": auth.AUDIENCE, "iat": NOW, "exp": NOW + 60})
    with pytest.raises(auth.InvalidTokenError):
        auth.verify(f"{header}.{claims}.", KEY, now=NOW)


def test_expired_token_is_refused() -> None:
    token = auth.issue("bruno.leroy", KEY, ttl=60, now=NOW)
    assert auth.verify(token, KEY, now=NOW + 60 + auth.LEEWAY) == "bruno.leroy"
    with pytest.raises(auth.InvalidTokenError, match="expired"):
        auth.verify(token, KEY, now=NOW + 61 + auth.LEEWAY)


def test_token_from_the_future_is_refused() -> None:
    token = auth.issue("bruno.leroy", KEY, now=NOW + 3600)
    with pytest.raises(auth.InvalidTokenError, match="future"):
        auth.verify(token, KEY, now=NOW)


def _signed(header: dict[str, object], claims: dict[str, object]) -> str:
    head, body = _part(header), _part(claims)
    return f"{head}.{body}.{auth._sign(f'{head}.{body}', KEY)}"  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("header", "claims", "message"),
    [
        ({"alg": "HS512"}, {"sub": "a", "aud": auth.AUDIENCE, "iat": NOW, "exp": NOW}, "algorithm"),
        ({"alg": "HS256"}, {"sub": "a", "aud": "other", "iat": NOW, "exp": NOW}, "audience"),
        ({"alg": "HS256"}, {"sub": "a", "aud": auth.AUDIENCE, "iat": NOW}, "expiry"),
        ({"alg": "HS256"}, {"sub": "a", "aud": auth.AUDIENCE, "iat": True, "exp": True}, "expiry"),
        ({"alg": "HS256"}, {"sub": "", "aud": auth.AUDIENCE, "iat": NOW, "exp": NOW}, "subject"),
        ({"alg": "HS256"}, {"sub": 7, "aud": auth.AUDIENCE, "iat": NOW, "exp": NOW}, "subject"),
    ],
)
def test_signed_but_invalid_claims_are_refused(
    header: dict[str, object], claims: dict[str, object], message: str
) -> None:
    with pytest.raises(auth.InvalidTokenError, match=message):
        auth.verify(_signed(header, claims), KEY, now=NOW)


@pytest.mark.parametrize(
    "token", ["", "a.b", "a.b.c.d", "!!.??.**", "e30.e30", "e30.e30.é", "é.é.é"]
)
def test_malformed_tokens_are_refused(token: str) -> None:
    with pytest.raises(auth.InvalidTokenError):
        auth.verify(token, KEY, now=NOW)


@pytest.mark.parametrize("value", ["", "short"])
def test_no_usable_secret_means_no_identity(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("RAG_TOKEN_SECRET", value)
    with pytest.raises(auth.MissingSecretError):
        auth.secret()
