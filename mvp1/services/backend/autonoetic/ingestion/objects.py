"""Object storage behind a small interface (ADR 003).

Keys are always inside the owner's namespace, ``users/<user_id>/...``. The database enforces
the same rule on ``artifacts.object_key``. MVP 1 uses the filesystem backend on a Docker
volume; an S3-compatible backend is chosen before deployment.
"""

import os
import re
import tempfile
from pathlib import Path
from typing import Protocol
from uuid import UUID

_KEY = re.compile(r"^users/[0-9a-f-]{36}/[A-Za-z0-9/_.-]+$")


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...


def artifact_key(user_id: UUID, sha256: str) -> str:
    """Content-addressed per user: the same bytes from two users are two objects."""
    return f"users/{user_id}/artifacts/{sha256}"


def _check_key(key: str) -> str:
    if not _KEY.match(key) or ".." in key.split("/"):
        raise ValueError(f"invalid object key {key!r}")
    return key


class FilesystemObjectStore:
    """Atomic writes (temporary file, fsync, rename) under one root directory."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / _check_key(key)).resolve()
        if self.root not in path.parents:
            raise ValueError("object key escapes the storage root")
        return path

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
