"""Regression tests for the SaaS backend's password and token primitives."""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
sys.path.insert(0, str(BACKEND_DIR))

from auth_security import (  # noqa: E402
    create_access_token,
    hash_password,
    read_access_token,
    read_access_token_version,
    verify_password,
)


def test_password_hash_uses_unique_salts_and_verifies():
    first = hash_password("correct horse battery staple")
    second = hash_password("correct horse battery staple")

    assert first != second
    assert verify_password("correct horse battery staple", first)
    assert verify_password("correct horse battery staple", second)
    assert not verify_password("wrong password", first)


def test_password_verification_rejects_malformed_hashes():
    assert not verify_password("password", "not-a-valid-hash")
    assert not verify_password("password", "pbkdf2_sha256$not-a-number$a$b")


def test_access_token_round_trip_and_tampering():
    token = create_access_token(12345, expires_in=60)

    assert read_access_token(token) == 12345
    payload, signature = token.split(".", 1)
    tampered = payload[:-1] + ("A" if payload[-1] != "A" else "B") + "." + signature
    assert read_access_token(tampered) is None


def test_expired_access_token_is_rejected():
    token = create_access_token(12345, expires_in=-1)

    assert read_access_token(token) is None


def test_access_token_version_can_revoke_old_sessions():
    token = create_access_token(9876, expires_in=60, auth_version=4)
    assert read_access_token(token) == 9876
    assert read_access_token_version(token) == 4
