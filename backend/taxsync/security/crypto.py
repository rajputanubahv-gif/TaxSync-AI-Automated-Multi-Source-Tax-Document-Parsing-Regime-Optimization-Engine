"""Encryption at rest (Fernet = AES-128-CBC + HMAC-SHA256). Used for document records, tax results and
uploaded files. ENCRYPTION_KEY may hold several comma-separated keys: the first encrypts, all decrypt."""
import json

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

import config

_fernet = MultiFernet([Fernet(k.encode()) for k in config.ENCRYPTION_KEYS])


def encrypt_bytes(data: bytes) -> bytes:
    return _fernet.encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    try:
        return _fernet.decrypt(token)
    except InvalidToken as e:
        raise ValueError("data cannot be decrypted with the configured ENCRYPTION_KEY") from e


def encrypt_json(obj) -> str:
    return encrypt_bytes(json.dumps(obj, separators=(",", ":")).encode()).decode()


def decrypt_json(token: str):
    return json.loads(decrypt_bytes(token.encode()))


def rotate(token: str) -> str:
    """re-encrypt with the newest key (after adding a new key in front of ENCRYPTION_KEY)"""
    return _fernet.rotate(token.encode()).decode()
