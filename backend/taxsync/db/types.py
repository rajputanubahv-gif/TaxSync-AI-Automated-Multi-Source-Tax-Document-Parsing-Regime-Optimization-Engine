"""Column types that encrypt on the way into the database and decrypt on the way out.
The database (and its backups) only ever holds ciphertext for these columns."""
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from taxsync.security.crypto import decrypt_bytes, decrypt_json, encrypt_bytes, encrypt_json


class EncryptedJSON(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt_json(value)

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt_json(value)


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt_bytes(value.encode()).decode()

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt_bytes(value.encode()).decode()
