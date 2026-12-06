"""Docker-backed fixtures for the harness integration tests (PostgreSQL and Chroma).

Mirrors the backend's integration fixtures: a fresh database per session with every migration
and the login roles, and a throwaway Chroma server. ``AUTONOETIC_TEST_OWNER_URL`` and
``AUTONOETIC_TEST_CHROMA_URL`` point at existing servers instead.
"""

import os
from collections.abc import Iterator

import pytest

from autonoetic_eval.harness.database import Database, fresh_database, wait_for_chroma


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
