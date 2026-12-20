"""Authenticated encryption helpers for provider credentials."""
import os

from cryptography.fernet import Fernet, InvalidToken


def _fernet() -> Fernet:
    key = os.getenv("ENVFIX_CREDENTIAL_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError("ENVFIX_CREDENTIAL_ENCRYPTION_KEY is not configured")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise RuntimeError("ENVFIX_CREDENTIAL_ENCRYPTION_KEY must be a valid Fernet key") from exc


def encrypt_provider_secret(secret: str) -> str:
    if not secret or not secret.strip():
        raise ValueError("Provider API key cannot be empty")
    return _fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_provider_secret(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise RuntimeError("Provider credential could not be decrypted; verify the encryption key") from exc


def provider_key_hint(secret: str) -> str:
    return "••••" + secret[-4:]
