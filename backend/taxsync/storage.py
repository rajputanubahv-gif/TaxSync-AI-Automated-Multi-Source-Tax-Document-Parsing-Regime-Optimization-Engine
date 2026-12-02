"""Uploaded files on disk - always encrypted (Fernet), one folder per case, removed with the case."""
import shutil
from pathlib import Path

import config
from taxsync.security.crypto import decrypt_bytes, encrypt_bytes


def case_dir(case_id) -> Path:
    return config.UPLOAD_DIR / case_id


def save_encrypted(case_id, name, data: bytes) -> str:
    folder = case_dir(case_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(encrypt_bytes(data))
    return f"{case_id}/{name}"


def load_decrypted(rel: str) -> bytes:
    p = (config.UPLOAD_DIR / rel).resolve()
    if config.UPLOAD_DIR.resolve() not in p.parents:          # never leave the upload folder
        raise ValueError("bad stored file path")
    return decrypt_bytes(p.read_bytes())


def delete_file(rel: str | None):
    if rel:
        (config.UPLOAD_DIR / rel).unlink(missing_ok=True)


def delete_case_files(case_id):
    """-> how many stored files were removed"""
    d = case_dir(case_id)
    n = sum(1 for p in d.rglob("*") if p.is_file()) if d.exists() else 0
    shutil.rmtree(d, ignore_errors=True)
    return n
