"""Neo4j as a derived, rebuildable graph store (MVP2 3, C15; ADR 006).

PostgreSQL is the only truth. The graph is a projection of it, optional behind
``AUTONOETIC_GRAPH_ENABLED`` (``capability.graph``), and every ID read from it is revalidated in
PostgreSQL before use (:mod:`autonoetic.projection.graph.revalidate`).

* :mod:`~autonoetic.projection.graph.repository`: ``GraphRepository``, the only place Cypher
  lives. Every query is scoped by a ``$user_id`` parameter the repository injects.
* :mod:`~autonoetic.projection.graph.cypher_lint`: the CI lint that keeps it that way.
* :mod:`~autonoetic.projection.graph.revalidate`: drops graph IDs PostgreSQL does not confirm.
"""
