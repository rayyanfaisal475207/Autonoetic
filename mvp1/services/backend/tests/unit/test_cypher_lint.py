"""The Cypher lint (MVP2 3, A25): no Cypher outside GraphRepository, every query scoped."""

from pathlib import Path

from autonoetic.projection.graph.cypher_lint import (
    DEFAULT_ROOTS,
    MVP1,
    REPOSITORY,
    check_source,
    lint,
    main,
)

ELSEWHERE = Path("autonoetic/retrieval/graph.py")


def _messages(source: str, *, is_repository: bool = False) -> list[str]:
    return [f.message for f in check_source(source, ELSEWHERE, is_repository=is_repository)]


def test_the_codebase_passes() -> None:
    findings = lint([MVP1 / root for root in DEFAULT_ROOTS])
    assert [str(f) for f in findings] == []


def test_the_repository_is_where_the_lint_looks() -> None:
    assert (MVP1 / "services/backend" / REPOSITORY).is_file()


def test_cli_exit_codes(tmp_path: Path) -> None:
    clean = tmp_path / "clean.py"
    clean.write_text('SQL = "SELECT id FROM users WHERE id = :id"\n', encoding="utf-8")
    assert main([str(clean)]) == 0
    dirty = tmp_path / "dirty.py"
    dirty.write_text('Q = "MATCH (n:Person) RETURN n"\n', encoding="utf-8")
    assert main([str(dirty)]) == 1


def test_cypher_outside_the_repository_fails() -> None:
    samples = [
        'Q = "MATCH (n:Person {user_id: $user_id}) RETURN n"',
        'Q = "OPTIONAL MATCH (a)-[r]->(b) RETURN b"',
        'Q = "MERGE (n:Person {canonical_id: $id})"',
        'Q = "CREATE (n:Person {name: $name})"',
        'Q = "MATCH (n) DETACH DELETE n"',
        'Q = "CREATE CONSTRAINT x IF NOT EXISTS FOR (n:Person) REQUIRE n.id IS UNIQUE"',
        'Q = "SHOW INDEXES"',
        'Q = "CALL db.labels()"',
        'Q = "UNWIND $rows AS row RETURN row"',
        'Q = "(a)-[r:WORKS_ON]->(b)"',
        'label = "Person"\nQ = f"MATCH (n:{label}) RETURN n"',
        'Q = ("MATCH (n) "\n     "RETURN n")',
    ]
    for source in samples:
        assert _messages(source) == ["Cypher outside GraphRepository"], source


def test_sql_and_prose_are_not_cypher() -> None:
    samples = [
        'Q = "SELECT * FROM users u JOIN sources s ON s.user_id = u.id"',
        'Q = "CREATE INDEX chunks_user_idx ON chunks (user_id)"',
        'Q = "MERGE INTO t USING s ON t.id = s.id"',
        'Q = "FOREIGN KEY (a) REFERENCES b (id) MATCH FULL"',
        'MSG = "no match (yet) for this query"',
        'def f():\n    """Docstrings may say MATCH (n) RETURN n."""\n',
    ]
    for source in samples:
        assert _messages(source) == [], source


def test_repository_queries_need_user_id() -> None:
    scoped = 'Q = "MATCH (n:Person {user_id: $user_id}) RETURN n"'
    unscoped = 'Q = "MATCH (n:Person) RETURN n"'
    fstring_unscoped = 'label = "Person"\nQ = f"MATCH (n:{label}) WHERE n.id = $id RETURN n"'
    fstring_scoped = 'label = "Person"\nQ = f"MATCH (n:{label} {{user_id: $user_id}}) RETURN n"'
    near_miss = 'Q = "MATCH (n:Person {user_id: $user_idx}) RETURN n"'
    assert _messages(scoped, is_repository=True) == []
    assert _messages(fstring_scoped, is_repository=True) == []
    assert _messages(unscoped, is_repository=True) == ["graph query without $user_id"]
    assert _messages(fstring_unscoped, is_repository=True) == ["graph query without $user_id"]
    assert _messages(near_miss, is_repository=True) == ["graph query without $user_id"]


def test_schema_statements_are_the_only_unscoped_queries() -> None:
    samples = [
        'Q = "CREATE CONSTRAINT person_canonical_id IF NOT EXISTS FOR (n:Person) REQUIRE n.canonical_id IS UNIQUE"',
        'Q = "CREATE INDEX person_user_id IF NOT EXISTS FOR (n:Person) ON (n.user_id)"',
        'Q = "SHOW CONSTRAINTS YIELD name RETURN name"',
    ]
    for source in samples:
        assert _messages(source, is_repository=True) == [], source


def test_the_driver_is_imported_only_by_the_repository() -> None:
    for source in ("import neo4j", "from neo4j import GraphDatabase", "import neo4j.exceptions"):
        assert _messages(source) == ["neo4j driver imported outside GraphRepository"]
        assert _messages(source, is_repository=True) == []
    assert _messages("from .neo4j import helper") == []  # a relative module of that name


def test_tests_folders_are_not_checked(tmp_path: Path) -> None:
    tests = tmp_path / "pkg" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_x.py").write_text('Q = "MATCH (n) RETURN n"\n', encoding="utf-8")
    assert lint([tmp_path]) == []
