from datetime import datetime, timedelta, timezone

import jwt
import pyotp
from cryptography.fernet import Fernet, InvalidToken
from pwdlib import PasswordHash

from app.config import settings


password_hash = PasswordHash.recommended()


class SecurityConfigurationError(RuntimeError):
    pass


def _fernet() -> Fernet:
    if not settings.pii_encryption_key:
        raise SecurityConfigurationError("PII_ENCRYPTION_KEY is required to store customer data.")
    try:
        return Fernet(settings.pii_encryption_key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise SecurityConfigurationError("PII_ENCRYPTION_KEY must be a valid Fernet key.") from exc


def encrypt_sensitive(value: str) -> bytes:
    return _fernet().encrypt(value.encode("utf-8"))


def decrypt_sensitive(value: bytes) -> str:
    try:
        return _fernet().decrypt(value).decode("utf-8")
    except InvalidToken as exc:
        raise SecurityConfigurationError("Stored personal data cannot be decrypted; verify encryption key.") from exc


def hash_password(value: str) -> str:
    return password_hash.hash(value)


def verify_password(value: str, hashed: str) -> bool:
    return password_hash.verify(value, hashed)


def create_access_token(user_id: int, role: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)
    return jwt.encode(
        {"sub": str(user_id), "role": role, "exp": expires, "iat": datetime.now(timezone.utc)},
        settings.jwt_secret,
        algorithm="HS256",
    )


def decode_access_token(token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])


def verify_totp(encrypted_secret: bytes, code: str | None) -> bool:
    if not code:
        return False
    secret = decrypt_sensitive(encrypted_secret)
    return pyotp.TOTP(secret).verify(code, valid_window=1)
