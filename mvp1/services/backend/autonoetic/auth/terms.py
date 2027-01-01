"""The current product terms, held by the server (REQ-4.1-01).

``config/accounts/product-terms.json`` holds the version and the text. Registration, Google
sign-up and accepting the terms again all record this text and version, whatever the client
sends: a client may only say which version it showed, and an older one is refused.
"""

import hashlib
import json
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PRODUCT_TERMS_PATH = (
    Path(__file__).resolve().parents[4] / "config" / "accounts" / "product-terms.json"
)
PRODUCT_TERMS_ENV = "AUTONOETIC_PRODUCT_TERMS"
PRODUCT = "product"


@dataclass(frozen=True)
class ProductTerms:
    version: str
    text: str

    @property
    def text_hash(self) -> str:
        return "sha256:" + hashlib.sha256(self.text.encode("utf-8")).hexdigest()


class OutdatedTermsError(ValueError):
    """The client showed terms other than the current ones."""

    def __init__(self, current: ProductTerms) -> None:
        super().__init__(
            f"these product terms are no longer current: the current terms are"
            f" version {current.version}"
        )
        self.current = current


@cache
def _load(path: str) -> ProductTerms:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    version, paragraphs = raw["version"], raw["paragraphs"]
    if not isinstance(version, str) or not version or not isinstance(paragraphs, list):
        raise ValueError(f"{path}: needs a version and a list of paragraphs")
    return ProductTerms(version, "\n\n".join(str(p) for p in paragraphs))


def product_terms() -> ProductTerms:
    return _load(os.environ.get(PRODUCT_TERMS_ENV) or str(PRODUCT_TERMS_PATH))


def current_terms(version: str | None, text: str | None = None) -> ProductTerms:
    """The current terms, if what the client showed is them (``None``: it didn't say)."""
    terms = product_terms()
    if (version is not None and version != terms.version) or (
        text is not None and text != terms.text
    ):
        raise OutdatedTermsError(terms)
    return terms
