"""RS256 tokens signed like Google's, for webhook and sign-in tests.

Google signs Pub/Sub push tokens and ID tokens with RS256 and publishes the public keys as a
JWKS (``https://www.googleapis.com/oauth2/v3/certs``). The mock does the same with a key made at
start-up and served at ``GET /oauth2/v3/certs``, so the backend's verifier runs unchanged
against it. A second, unpublished key signs **forged** tokens: same shape, wrong signature.
"""

import base64
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _new_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _kid(key: rsa.RSAPrivateKey) -> str:
    numbers = key.public_key().public_numbers()
    return hashlib.sha256(str(numbers.n).encode()).hexdigest()[:16]


@dataclass
class Signer:
    """One published key (``jwks``) and one unpublished key for forgeries."""

    key: rsa.RSAPrivateKey = field(default_factory=_new_key)
    forger: rsa.RSAPrivateKey = field(default_factory=_new_key)

    def jwks(self) -> dict[str, Any]:
        numbers = self.key.public_key().public_numbers()
        return {
            "keys": [
                {
                    "kty": "RSA",
                    "alg": "RS256",
                    "use": "sig",
                    "kid": _kid(self.key),
                    "n": b64url(numbers.n.to_bytes((numbers.n.bit_length() + 7) // 8, "big")),
                    "e": b64url(numbers.e.to_bytes((numbers.e.bit_length() + 7) // 8, "big")),
                }
            ]
        }

    def sign(self, claims: dict[str, Any], *, forged: bool = False) -> str:
        """A compact JWS. ``forged`` signs with the unpublished key but keeps the published
        ``kid``, as an attacker copying a real header would."""
        header = {"alg": "RS256", "typ": "JWT", "kid": _kid(self.key)}
        signing_input = (
            f"{b64url(json.dumps(header, separators=(',', ':')).encode())}."
            f"{b64url(json.dumps(claims, separators=(',', ':')).encode())}"
        )
        key = self.forger if forged else self.key
        signature = key.sign(signing_input.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
        return f"{signing_input}.{b64url(signature)}"

    def unsigned(self, claims: dict[str, Any]) -> str:
        """An unsecured JWT (``alg: none``, empty signature): a verifier must refuse it."""
        header = {"alg": "none", "typ": "JWT", "kid": _kid(self.key)}
        return (
            f"{b64url(json.dumps(header, separators=(',', ':')).encode())}."
            f"{b64url(json.dumps(claims, separators=(',', ':')).encode())}."
        )
