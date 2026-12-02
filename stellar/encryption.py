"""Server-side encryption for Stellar secret seeds.

Private keys are NEVER exposed to the frontend and NEVER stored as ordinary
application text. Secrets are encrypted at rest with Fernet (AES-128-CBC +
HMAC-SHA256); the encryption key is derived from Django's SECRET_KEY.

See SRS §13 / SAD §8.4 / §10.7: private keys must never be exposed to the
frontend or stored as ordinary application text; signing is isolated from
ordinary application logic.
"""

import base64
import hashlib

from cryptography.fernet import Fernet
from django.conf import settings


def _fernet() -> Fernet:
    import os

    # Prefer a dedicated key (SAD §10.7 secure key management); fall back to
    # a key derived from Django's SECRET_KEY.
    secret = os.environ.get("STELLAR_ENCRYPTION_KEY") or settings.SECRET_KEY
    key_material = hashlib.sha256(secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(key_material))


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(token: str) -> str:
    return _fernet().decrypt(token.encode("utf-8")).decode("utf-8")
