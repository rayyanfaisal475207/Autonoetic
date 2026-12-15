"""Neo4j for integration tests (MVP2 3): the Compose image, started with testcontainers."""

import os
import secrets
from dataclasses import dataclass
from typing import Any

from autonoetic.config import Settings
from autonoetic.projection.graph.repository import GraphRepository, graph_repository_from

# The world-model Compose profile's pin, digest included.
NEO4J_IMAGE = (
    "neo4j:5.26.35-community-ubi10"
    "@sha256:2f1ba7b2ae6a443b337d1bb2667f2d508972b051d8545bd43232be25e51b924c"
)


@dataclass(frozen=True)
class Neo4jServer:
    url: str
    user: str
    password: str


def configured_neo4j() -> Neo4jServer | None:
    """``AUTONOETIC_TEST_NEO4J_URL`` (with ``_USER`` and ``_PASSWORD``), like the PostgreSQL
    and Chroma overrides; unset, the tests start their own container."""
    url = os.environ.get("AUTONOETIC_TEST_NEO4J_URL")
    if not url:
        return None
    return Neo4jServer(
        url,
        os.environ.get("AUTONOETIC_TEST_NEO4J_USER", "neo4j"),
        os.environ["AUTONOETIC_TEST_NEO4J_PASSWORD"],
    )


def start_neo4j(image: str = NEO4J_IMAGE) -> tuple[Any, Neo4jServer]:
    """A throwaway Neo4j with a small memory budget. The caller stops the container."""
    os.environ.setdefault("TESTCONTAINERS_RYUK_DISABLED", "true")
    from testcontainers.community.neo4j import Neo4jContainer

    # Hex, not token_urlsafe: the image passes the password to `neo4j-admin dbms
    # set-initial-password`, which reads one starting with "-" as an option and exits 64
    # before Neo4j logs anything: about one start in 64 failed that way in CI.
    password = secrets.token_hex(18)
    container = (
        Neo4jContainer(image, password=password)
        .with_env("NEO4J_server_memory_heap_initial__size", "256m")
        .with_env("NEO4J_server_memory_heap_max__size", "512m")
        .with_env("NEO4J_server_memory_pagecache_size", "64m")
        .with_env("NEO4J_dbms_usage__report_enabled", "false")
    )
    container.start()
    return container, Neo4jServer(container.get_connection_url(), container.username, password)


def connect(server: Neo4jServer, *, retry_after_s: float = 15.0) -> GraphRepository:
    return graph_repository_from(
        Settings(
            graph_enabled=True,
            neo4j_url=server.url,
            neo4j_user=server.user,
            neo4j_password=server.password,
            neo4j_timeout_s=3.0,
            neo4j_retry_after_s=retry_after_s,
        )
    )
