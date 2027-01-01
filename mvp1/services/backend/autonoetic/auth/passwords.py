"""Password hashing with argon2id (argon2-cffi defaults: RFC 9106 low-memory profile), and the
password policy (REQ-4.1-02).

The policy refuses a password shorter than 12 characters, and a common one, checked on the
server against a bundled list (``config/accounts/common-passwords-10k.txt``, SecLists' 10,000
most common passwords, MIT; ``datasets/LICENCES.md``). A long password is rarely on the list
as it is, so each candidate is also reduced before the lookup: case is folded, common symbol
substitutions are undone (``p@ssw0rd``), digits and symbols added at either end are dropped
(``Football2024!``), and a repeated word is taken once (``qwertyqwerty``). A run of one
character, or a straight sequence (``123456789012``, ``abcdefghijkl``), is refused too. Breach
corpora aren't checked: that needs a network service, and passwords never leave the server.
"""

import hashlib
import os
import secrets
import string
from functools import cache
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 1024

_hasher = PasswordHasher()
# Verified when the account doesn't exist, so a failed login takes about the same time either way.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


COMMON_PASSWORDS_PATH = (
    Path(__file__).resolve().parents[4] / "config" / "accounts" / "common-passwords-10k.txt"
)
COMMON_PASSWORDS_ENV = "AUTONOETIC_COMMON_PASSWORDS"
COMMON = "this password is too common, or a common password with a few characters added"
# Undo the usual look-alike substitutions before the lookup.
_LOOKALIKES = str.maketrans(
    {"@": "a", "4": "a", "3": "e", "1": "i", "!": "i", "0": "o"}
    | {"$": "s", "5": "s", "7": "t", "+": "t"}
)
_AFFIX = string.digits + string.punctuation + string.whitespace


class WeakPasswordError(ValueError):
    pass


@cache
def common_passwords(path: str | None = None) -> frozenset[str]:
    """The bundled list, lower-cased (one password per line)."""
    source = Path(path or os.environ.get(COMMON_PASSWORDS_ENV) or COMMON_PASSWORDS_PATH)
    lines = source.read_text(encoding="utf-8").splitlines()
    return frozenset(w.strip().lower() for w in lines if w.strip())


def _once(word: str) -> str:
    """``word`` without repetition: ``abcabcabc`` becomes ``abc``."""
    for size in range(1, len(word) // 2 + 1):
        if len(word) % size == 0 and word[:size] * (len(word) // size) == word:
            return word[:size]
    return word


def _is_run(word: str) -> bool:
    """One character repeated, or a straight sequence up or down (digits wrap: 7890123)."""
    if len(word) < 2:
        return False
    steps = set()
    for a, b in zip(word, word[1:], strict=False):
        if a.isdigit() and b.isdigit():
            steps.add((int(b) - int(a)) % 10)
        else:
            steps.add(ord(b) - ord(a))
    return steps in ({0}, {1}, {-1}, {9})


def _candidates(password: str) -> set[str]:
    folded = password.strip().lower()
    core = folded.strip(_AFFIX)  # added digits and symbols dropped before the look-alikes
    forms = {folded, core, core.translate(_LOOKALIKES), folded.translate(_LOOKALIKES)}
    forms |= {_once(f) for f in set(forms)}
    return {f for f in forms if f}


def is_common_password(password: str) -> bool:
    if _is_run(password.strip().lower()):
        return True
    listed = common_passwords()
    return any(form in listed for form in _candidates(password))


def check_password_policy(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPasswordError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise WeakPasswordError(f"password must be at most {MAX_PASSWORD_LENGTH} characters")
    if is_common_password(password):
        raise WeakPasswordError(COMMON)


def hash_password(password: str) -> str:
    check_password_policy(password)
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-shape check: always runs one argon2 verification."""
    target = password_hash or _DUMMY_HASH
    try:
        ok = _hasher.verify(target, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return ok and password_hash is not None


def new_session_token() -> tuple[str, str]:
    """Return ``(token, token_hash)``. Only the hash is stored; the token goes in the cookie."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def hash_client_value(value: str | None) -> str | None:
    """Hash an IP address or user agent before storing it."""
    if not value:
        return None
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]
