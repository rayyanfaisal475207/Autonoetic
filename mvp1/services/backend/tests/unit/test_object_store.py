"""Filesystem object store: tenant-namespaced keys and atomic writes."""

from pathlib import Path
from uuid import UUID

import pytest

from autonoetic.ingestion.objects import FilesystemObjectStore, artifact_key

USER = UUID("0190f5c9-0000-7000-8000-0000000000aa")


def test_object_store_keys_are_namespaced_and_atomic(tmp_path: Path) -> None:
    store = FilesystemObjectStore(tmp_path)
    key = artifact_key(USER, "a" * 64)
    assert key == f"users/{USER}/artifacts/{'a' * 64}"
    store.put(key, b"bytes")
    assert store.exists(key) and store.get(key) == b"bytes"
    assert not list(tmp_path.rglob(".upload-*"))  # no temporary file left behind
    store.delete(key)
    assert not store.exists(key)
    for bad in ("users/../../etc/passwd", "artifacts/x", f"users/{USER}/../other"):
        with pytest.raises(ValueError):
            store.put(bad, b"x")
