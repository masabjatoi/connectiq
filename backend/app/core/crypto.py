"""Encryption for secrets ConnectIQ must keep, such as LinkedIn access tokens (Fernet: AES-128-CBC with HMAC)."""

from cryptography.fernet import Fernet, InvalidToken

from app.config import get_settings
from app.core.errors import AppError


class EncryptionNotConfiguredError(AppError):
    status_code = 503


def _fernet() -> Fernet:
    key = get_settings().token_encryption_key
    if key is None:
        raise EncryptionNotConfiguredError(
            "crypto.not_configured", "Set TOKEN_ENCRYPTION_KEY in .env before connecting accounts."
        )
    try:
        return Fernet(key.get_secret_value().encode())
    except ValueError:
        raise EncryptionNotConfiguredError(
            "crypto.bad_key", "TOKEN_ENCRYPTION_KEY isn't a valid key. Generate a new one."
        ) from None


def configured() -> bool:
    try:
        _fernet()
    except EncryptionNotConfiguredError:
        return False
    return True


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    """The plain value, or None if it can't be read (the key changed): the account then needs reconnecting."""
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None
