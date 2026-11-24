"""AES-256-GCM encryption for OAuth tokens and PKCE verifiers.

Keys are configured as ``AUTONOETIC_TOKEN_KEYS="kid1:<base64url 32 bytes>,kid2:..."`` with
``AUTONOETIC_ACTIVE_TOKEN_KEY_ID`` naming the key used for new ciphertexts. Every ciphertext
records its key ID, so keys rotate without downtime: decrypt with the old key, re-encrypt with
the active one, then remove the old key.

Associated data binds each ciphertext to its row and field, so a ciphertext copied to another
account or column fails to decrypt.
"""

import base64
import os
from dataclasses import dataclass
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

NONCE_BYTES = 12
KEY_BYTES = 32


class KeyringError(ValueError):
    pass


class DecryptionError(ValueError):
    pass


def token_aad(account_id: UUID, field: str) -> bytes:
    return f"secrets.oauth_tokens:{account_id}:{field}".encode()


def pending_aad(pending_id: UUID) -> bytes:
    return f"oauth_pending:{pending_id}:code_verifier".encode()


def new_key() -> str:
    """A new random key, base64url-encoded, for ``AUTONOETIC_TOKEN_KEYS``."""
    return base64.urlsafe_b64encode(os.urandom(KEY_BYTES)).decode().rstrip("=")


@dataclass(frozen=True)
class Keyring:
    keys: dict[str, bytes]
    active_key_id: str

    def __post_init__(self) -> None:
        if self.active_key_id not in self.keys:
            raise KeyringError(f"active key {self.active_key_id!r} is not configured")
        for kid, key in self.keys.items():
            if len(key) != KEY_BYTES:
                raise KeyringError(f"key {kid!r} must be {KEY_BYTES} bytes")

    def __repr__(self) -> str:  # never print key material
        return f"Keyring(key_ids={sorted(self.keys)!r}, active={self.active_key_id!r})"

    @classmethod
    def from_spec(cls, spec: str, active_key_id: str) -> "Keyring":
        keys: dict[str, bytes] = {}
        for part in filter(None, (p.strip() for p in spec.split(","))):
            kid, sep, encoded = part.partition(":")
            if not sep or not kid:
                raise KeyringError("each key must look like '<key id>:<base64url key>'")
            padded = encoded + "=" * (-len(encoded) % 4)
            keys[kid] = base64.urlsafe_b64decode(padded)
        return cls(keys, active_key_id)

    def encrypt(self, plaintext: str, aad: bytes) -> tuple[str, bytes]:
        nonce = os.urandom(NONCE_BYTES)
        ciphertext = AESGCM(self.keys[self.active_key_id]).encrypt(nonce, plaintext.encode(), aad)
        return self.active_key_id, nonce + ciphertext

    def decrypt(self, key_id: str, blob: bytes, aad: bytes) -> str:
        key = self.keys.get(key_id)
        if key is None:
            raise DecryptionError(f"key {key_id!r} is not configured")
        try:
            return AESGCM(key).decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], aad).decode()
        except InvalidTag as exc:
            raise DecryptionError("ciphertext failed authentication") from exc

    def needs_rotation(self, key_id: str) -> bool:
        return key_id != self.active_key_id
