"""REQ-4.3-13: an embedder for the active model is built from the configured one."""

import pytest

from autonoetic.projection.embedding_versions import (
    EmbedderUnavailableError,
    EmbeddingVersion,
    embedder_for,
    kind_of,
)
from autonoetic.projection.embeddings import HashingEmbedder, OllamaEmbedder


def test_the_configured_model_is_used_as_it_is() -> None:
    configured = HashingEmbedder()
    version = EmbeddingVersion(configured.model_version, "hash", 256, "active")
    assert embedder_for(version, configured) is configured


def test_another_hash_model_gets_its_own_dimension() -> None:
    old = embedder_for(EmbeddingVersion("hash-v1-64", "hash", 64, "active"), HashingEmbedder())
    assert (old.model_version, old.dimension) == ("hash-v1-64", 64)
    assert len(old.embed(["a question"])[0]) == 64


def test_a_server_model_is_reached_through_the_configured_server() -> None:
    configured = OllamaEmbedder("http://embed.invalid", "bge-m3", 1024)
    old = embedder_for(EmbeddingVersion("bge-base-en-v1.5", "ollama", 768, "active"), configured)
    assert kind_of(old) == "ollama" and old is not configured
    assert (old.model_version, old.dimension) == ("bge-base-en-v1.5", 768)
    assert (configured.model_version, configured.dimension) == ("bge-m3", 1024)  # untouched


def test_a_model_of_another_kind_is_refused() -> None:
    configured = OllamaEmbedder("http://embed.invalid", "bge-m3", 1024)
    with pytest.raises(EmbedderUnavailableError, match="needs a openai embedder"):
        embedder_for(EmbeddingVersion("text-embedding-3", "openai", 1536, "active"), configured)
