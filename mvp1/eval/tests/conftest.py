"""Docker-backed fixtures for the harness integration tests (PostgreSQL and Chroma).

Mirrors the backend's integration fixtures: a fresh database per session with every migration
and the login roles, and a throwaway Chroma server. ``AUTONOETIC_TEST_OWNER_URL`` and
``AUTONOETIC_TEST_CHROMA_URL`` point at existing servers instead.

``dev01`` is DEV-01 built with its MVP 2 parts, once per session (no Docker); ``dev01_mvp3``
adds its MVP 3 parts.
"""

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from autonoetic_eval.harness.database import Database, fresh_database, wait_for_chroma

DATASETS = Path(__file__).resolve().parents[2] / "datasets"


@pytest.fixture(scope="session")
def server_owner_url() -> Iterator[str]:
    configured = os.environ.get("AUTONOETIC_TEST_OWNER_URL")
    if configured:
        yield configured
        return
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from testcontainers.community.postgres import PostgresContainer

    container = PostgresContainer("postgres:16-alpine", driver="psycopg")
    container.start()
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


@pytest.fixture(scope="session")
def database(server_owner_url: str) -> Iterator[Database]:
    with fresh_database(server_owner_url) as db:
        yield db


@pytest.fixture(scope="session")
def chroma_url() -> Iterator[str]:
    configured = os.environ.get("AUTONOETIC_TEST_CHROMA_URL")
    if configured:
        yield configured
        return
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from testcontainers.core.container import DockerContainer

    container = (
        DockerContainer("chromadb/chroma:1.5.9")
        .with_env("ANONYMIZED_TELEMETRY", "FALSE")
        .with_exposed_ports(8000)
    )
    container.start()
    try:
        url = f"http://{container.get_container_host_ip()}:{container.get_exposed_port(8000)}"
        wait_for_chroma(url)
        yield url
    finally:
        container.stop()


@pytest.fixture(scope="session")
def dev01(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """DEV-01 with its MVP 2 parts (Gmail, Drive, meetings, gold), built from its spec."""
    from autonoetic_worldgen.build import build_world
    from autonoetic_worldgen.google_build import build_google

    path = tmp_path_factory.mktemp("mvp2") / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", path / "spec")
    build_world(path)
    build_google(path)
    return path


@pytest.fixture(scope="session")
def dev01_mvp3(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """DEV-01 with its MVP 2 and MVP 3 parts (goals, activity, proactive and planning gold)."""
    from autonoetic_worldgen.build import build_world
    from autonoetic_worldgen.google_build import build_google
    from autonoetic_worldgen.mvp3_build import build_mvp3

    path = tmp_path_factory.mktemp("mvp3") / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", path / "spec")
    build_world(path)
    build_google(path)
    build_mvp3(path, git_sha="test")
    return path
