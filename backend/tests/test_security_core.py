
from datetime import datetime, timedelta, timezone

import pytest
from jose import JWTError, jwt

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    session_claims,
    verify_password,
)


def test_password_hash_is_not_plain_text():
    password = "Strong-Test-Password-2026"

    hashed = hash_password(password)

    assert hashed != password
    assert verify_password(password, hashed)


def test_wrong_password_is_rejected():
    hashed = hash_password("Correct-Password-2026")

    assert not verify_password(
        "Incorrect-Password-2026",
        hashed,
    )


def test_password_hashes_are_salted():
    password = "Strong-Test-Password-2026"

    first = hash_password(password)
    second = hash_password(password)

    assert first != second
    assert verify_password(password, first)
    assert verify_password(password, second)


def test_access_token_contains_correct_claims():
    token = create_access_token(123, 4)

    payload = decode_token(token)

    assert payload["sub"] == "123"
    assert payload["type"] == "access"
    assert payload["ver"] == 4
    assert "exp" in payload


def test_refresh_token_contains_correct_claims():
    token = create_refresh_token(123, 4)

    payload = decode_token(token)

    assert payload["sub"] == "123"
    assert payload["type"] == "refresh"
    assert payload["ver"] == 4


def test_access_token_is_not_accepted_as_refresh():
    token = create_access_token(123, 0)

    with pytest.raises(JWTError):
        session_claims(token, "refresh")


def test_refresh_token_is_not_accepted_as_access():
    token = create_refresh_token(123, 0)

    with pytest.raises(JWTError):
        session_claims(token, "access")


def test_valid_access_token_returns_session_claims():
    token = create_access_token(123, 7)

    assert session_claims(token, "access") == (123, 7)


def test_valid_refresh_token_returns_session_claims():
    token = create_refresh_token(456, 2)

    assert session_claims(token, "refresh") == (456, 2)


def test_modified_signature_is_rejected():
    token = create_access_token(123, 0)

    header, payload, signature = token.split(".")

    replacement = "A" if signature[0] != "A" else "B"
    tampered = ".".join([
        header,
        payload,
        replacement + signature[1:],
    ])

    with pytest.raises(JWTError):
        decode_token(tampered)


@pytest.mark.parametrize(
    "subject",
    [
        "",
        "0",
        "-1",
        "abc",
        "1.5",
        "2147483648",
    ],
)
def test_invalid_user_id_is_rejected(subject):
    token = jwt.encode(
        {
            "sub": subject,
            "ver": 0,
            "type": "access",
            "exp": datetime.now(timezone.utc)
            + timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )

    with pytest.raises(JWTError):
        session_claims(token, "access")


@pytest.mark.parametrize(
    "version",
    [
        -1,
        "1",
        1.5,
        True,
    ],
)
def test_invalid_auth_version_is_rejected(version):
    token = jwt.encode(
        {
            "sub": "123",
            "ver": version,
            "type": "access",
            "exp": datetime.now(timezone.utc)
            + timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )

    with pytest.raises(JWTError):
        session_claims(token, "access")


def test_expired_token_is_rejected():
    token = jwt.encode(
        {
            "sub": "123",
            "ver": 0,
            "type": "access",
            "exp": datetime.now(timezone.utc)
            - timedelta(minutes=5),
        },
        settings.secret_key,
        algorithm=settings.algorithm,
    )

    with pytest.raises(JWTError):
        decode_token(token)
