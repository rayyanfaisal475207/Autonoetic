"""MVP1 2 document ingestion through the API, against PostgreSQL and the object store."""

import json
import statistics
import time
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from autonoetic_contracts.ids import uuid7
from fastapi.testclient import TestClient
from sqlalchemy import text

from autonoetic.api.app import create_app
from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings
from autonoetic.ingestion.inspect import MAX_UPLOAD_BYTES
from autonoetic.ingestion.objects import FilesystemObjectStore
from tests import docs_fixtures as f
from tests.integration.helpers import PASSWORD, START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration


class Env:
    def __init__(self, database: Database, store_root: Path) -> None:
        self.db = database
        self.store = FilesystemObjectStore(store_root)
        self.settings = Settings(
            environment="test", sse_poll_interval_s=0.05, sse_max_duration_s=0.5
        )

    def client(self, tenant: Tenant) -> TestClient:
        client = TestClient(
            create_app(
                settings=self.settings,
                engine=self.db.app,
                clock=SimulatedClock(START),
                object_store=self.store,
            )
        )
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": tenant.email, "password": PASSWORD}
            ).status_code
            == 204
        )
        return client


@pytest.fixture
def env(database: Database, tmp_path: Path) -> Env:
    return Env(database, tmp_path / "objects")


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="docs")


@pytest.fixture
def client(env: Env, tenant: Tenant) -> Iterator[TestClient]:
    with env.client(tenant) as c:
        yield c


def upload(
    client: TestClient, data: bytes, name: str, *, item: str | None = None, confirm: bool = False
):  # type: ignore[no-untyped-def]
    url = f"/api/v1/documents/{item}/versions" if item else "/api/v1/documents"
    form = {"confirm_reupload": "true"} if confirm else {}
    return client.post(url, files={"file": (name, data, "application/octet-stream")}, data=form)


def counts(db: Database, user_id: UUID) -> tuple[int, int, int]:
    row = owner_rows(
        db,
        "SELECT (SELECT count(*) FROM source_items WHERE user_id = :u),"
        " (SELECT count(*) FROM artifacts WHERE user_id = :u),"
        " (SELECT count(*) FROM document_versions WHERE user_id = :u)",
        u=user_id,
    )[0]
    return row[0], row[1], row[2]


# --- happy path --------------------------------------------------------------------------------


def test_upload_stores_item_artifact_version_object_and_event(
    client: TestClient, env: Env, tenant: Tenant
) -> None:
    response = upload(client, f.text_pdf(), "Course Syllabus v1.pdf")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["version_no"] == 1 and body["parse_status"] == "queued" and body["page_count"] == 1
    key = owner_rows(
        env.db,
        "SELECT object_key FROM artifacts WHERE id = (SELECT artifact_id FROM document_versions WHERE id = :v)",
        v=body["version_id"],
    )[0][0]
    assert key == f"users/{tenant.user_id}/artifacts/{body['sha256']}"
    assert env.store.get(key) == f.text_pdf()
    event = owner_rows(
        env.db,
        "SELECT event_type, payload FROM outbox_events WHERE aggregate_id = :i",
        i=body["item_id"],
    )[0]
    assert event.event_type == "source_item.changed" and event.payload["version_no"] == 1
    listed = client.get("/api/v1/documents").json()
    assert [d["title"] for d in listed] == ["Course Syllabus v1.pdf"]
    assert listed[0]["current_version"]["parse_status"] == "queued"
    assert "document.uploaded" in [
        r[0]
        for r in owner_rows(
            env.db, "SELECT action FROM audit_log WHERE user_id = :u", u=tenant.user_id
        )
    ]


@pytest.mark.parametrize(
    ("data", "name"),
    [(f.docx(), "charter.docx"), (f.TXT_UTF8, "note.txt"), (f.TXT_UTF16, "ur.txt")],
)
def test_docx_and_txt_uploads(client: TestClient, data: bytes, name: str) -> None:
    assert upload(client, data, name).status_code == 201


# --- duplicates, replacement, tombstones ------------------------------------------------------


def test_duplicate_upload_returns_the_existing_document(
    client: TestClient, env: Env, tenant: Tenant
) -> None:
    """REQ-4.3-05 (TC-4.3-03): the same bytes again answer 200 with the existing document,
    marked ``duplicate_of``, and nothing is stored twice."""
    first = upload(client, f.text_pdf(), "a.pdf")
    assert first.status_code == 201 and first.json()["duplicate_of"] is None
    again = upload(client, f.text_pdf(), "a copy.pdf")
    assert again.status_code == 200, again.text
    body = again.json()
    assert body["duplicate_of"] == first.json()["item_id"]
    for key in ("item_id", "version_id", "version_no", "sha256", "size_bytes", "mime"):
        assert body[key] == first.json()[key]
    assert counts(env.db, tenant.user_id) == (1, 1, 1)
    # Also when the bytes arrive as a "new version" of another document.
    other = upload(client, f.text_pdf("Something else."), "b.pdf").json()
    as_version = upload(client, f.text_pdf(), "a again.pdf", item=other["item_id"])
    assert as_version.status_code == 200
    assert as_version.json()["duplicate_of"] == first.json()["item_id"]
    assert counts(env.db, tenant.user_id) == (2, 2, 2)


def test_duplicate_of_a_document_being_deleted_is_refused(
    client: TestClient, env: Env, tenant: Tenant
) -> None:
    first = upload(client, f.text_pdf("Going away."), "gone.pdf").json()
    with env.db.owner.begin() as conn:  # deletion marks the item at once; cleanup follows
        conn.execute(
            text("UPDATE source_items SET status = 'deleted' WHERE id = :i"),
            {"i": first["item_id"]},
        )
    again = upload(client, f.text_pdf("Going away."), "gone.pdf")
    assert again.status_code == 409 and again.json()["code"] == "conflict"


def test_same_file_for_two_users_is_two_separate_artifacts(
    env: Env, tenant: Tenant, database: Database
) -> None:
    other = make_tenant(database.app, START, label="docs-other")
    with env.client(tenant) as a, env.client(other) as b:
        assert upload(a, f.text_pdf(), "s.pdf").status_code == 201
        assert upload(b, f.text_pdf(), "s.pdf").status_code == 201
    keys = {
        r[0]
        for r in owner_rows(
            env.db,
            "SELECT object_key FROM artifacts WHERE user_id IN (:a, :b)",
            a=tenant.user_id,
            b=other.user_id,
        )
    }
    assert len(keys) == 2


def test_replace_creates_version_two_and_keeps_history(client: TestClient, env: Env) -> None:
    v1 = upload(client, f.text_pdf("Final exam: 12 May 2026."), "syllabus.pdf").json()
    v2 = upload(
        client, f.text_pdf("Final exam: 19 May 2026."), "syllabus v2.pdf", item=v1["item_id"]
    )
    assert v2.status_code == 201 and v2.json()["version_no"] == 2
    detail = client.get(f"/api/v1/documents/{v1['item_id']}").json()
    assert [v["version_no"] for v in detail["versions"]] == [2, 1]
    assert detail["current_version"]["original_filename"] == "syllabus v2.pdf"
    same_as_v1 = upload(
        client, f.text_pdf("Final exam: 12 May 2026."), "again.pdf", item=v1["item_id"]
    )
    assert same_as_v1.status_code == 200 and same_as_v1.json()["version_no"] == 1
    versions = owner_rows(
        env.db,
        "SELECT aggregate_version FROM outbox_events WHERE aggregate_id = :i ORDER BY seq",
        i=v1["item_id"],
    )
    assert [r[0] for r in versions] == [1, 2]


def test_reupload_after_delete_needs_confirmation(
    client: TestClient, env: Env, tenant: Tenant
) -> None:
    data = f.text_pdf("Deleted earlier.")
    import hashlib

    with env.db.owner.begin() as conn:  # MVP1 5's deletion writes this tombstone
        conn.execute(
            text(
                "INSERT INTO tombstones (id, user_id, kind, key_hash, reason, created_at) VALUES (:id, :u, 'content_hash', :h, 'user_delete', now())"
            ),
            {"id": uuid7(START), "u": tenant.user_id, "h": hashlib.sha256(data).hexdigest()},
        )
    refused = upload(client, data, "old.pdf")
    assert refused.status_code == 409 and refused.json()["code"] == "previously_deleted"
    assert counts(env.db, tenant.user_id) == (0, 0, 0)
    accepted = upload(client, data, "old.pdf", confirm=True)
    assert accepted.status_code == 201 and accepted.json()["reupload_after_delete"] is True


# --- rejections store nothing -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "name", "status", "code"),
    [
        (f.scanned_pdf(), "scan.pdf", 422, "ocr_not_enabled"),
        (f.PNG, "photo.png", 422, "ocr_not_enabled"),
        (f.plain_zip(), "spoofed.pdf", 415, "unsupported_media_type"),
        (f.EXE, "virus.txt", 415, "unsupported_media_type"),
        (f.docx(macro=True), "macro.docx", 415, "unsupported_media_type"),
        (f.corrupt_pdf(), "broken.pdf", 422, "validation_failed"),
        (f.encrypted_pdf(), "locked.pdf", 422, "validation_failed"),
        (f.docx_bomb(), "bomb.docx", 422, "validation_failed"),
        (f.blank_pdf(501), "huge.pdf", 413, "payload_too_large"),
    ],
)
def test_rejected_uploads_store_nothing(
    client: TestClient, env: Env, tenant: Tenant, data: bytes, name: str, status: int, code: str
) -> None:
    response = upload(client, data, name)
    assert (response.status_code, response.json()["code"]) == (status, code)
    assert counts(env.db, tenant.user_id) == (0, 0, 0)
    assert not env.store.root.exists() or not any(p.is_file() for p in env.store.root.rglob("*"))


def test_oversized_upload_is_refused(client: TestClient, env: Env, tenant: Tenant) -> None:
    response = upload(client, b"a" * (MAX_UPLOAD_BYTES + 10), "big.txt")
    assert response.status_code == 413
    assert counts(env.db, tenant.user_id) == (0, 0, 0)


def test_missing_file_field_and_withdrawn_consent(client: TestClient) -> None:
    assert client.post("/api/v1/documents", data={"x": "1"}).status_code == 422
    product = next(
        c for c in client.get("/api/v1/consents").json() if c["consent_type"] == "product"
    )
    client.post(f"/api/v1/consents/{product['id']}/withdraw")
    assert upload(client, f.text_pdf(), "a.pdf").status_code == 403


def test_uploads_refused_while_the_upload_source_is_being_deleted(
    client: TestClient, env: Env, tenant: Tenant
) -> None:
    with env.db.owner.begin() as conn:
        conn.execute(
            text(
                "UPDATE sources SET retrieval_blocked_reason = 'deleting' WHERE user_id = :u AND source_type = 'upload'"
            ),
            {"u": tenant.user_id},
        )
    assert upload(client, f.text_pdf(), "a.pdf").status_code == 409


# --- isolation, status and SSE ----------------------------------------------------------------


def test_another_users_document_is_invisible(env: Env, tenant: Tenant, database: Database) -> None:
    other = make_tenant(database.app, START, label="docs-iso")
    with env.client(tenant) as a, env.client(other) as b:
        item = upload(a, f.text_pdf(), "mine.pdf").json()["item_id"]
        for path in (
            f"/api/v1/documents/{item}",
            f"/api/v1/documents/{item}/status",
            f"/api/v1/documents/{item}/events",
        ):
            assert b.get(path).status_code == 404, path
        replaced = upload(b, f.text_pdf("hijack"), "x.pdf", item=item)
        assert replaced.status_code == 404
        assert b.get("/api/v1/documents").json() == []


def test_status_and_sse_stream(client: TestClient, env: Env) -> None:
    item = upload(client, f.text_pdf(), "s.pdf").json()["item_id"]
    assert client.get(f"/api/v1/documents/{item}/status").json() == {
        "event": "job.progress",
        "document_id": item,
        "stage": "queued",
        "pct": 0,
    }
    # Queued with no parser yet: one event, then the stream ends at its time limit.
    with client.stream("GET", f"/api/v1/documents/{item}/events") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        events = [
            json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")
        ]
    assert [e["stage"] for e in events] == ["queued"]
    with env.db.owner.begin() as conn:  # MVP1 3's parser does this
        conn.execute(
            text(
                "UPDATE document_versions SET parse_status = 'parsed', searchable = true WHERE source_item_id = :i"
            ),
            {"i": item},
        )
    with client.stream("GET", f"/api/v1/documents/{item}/events") as response:
        events = [
            json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: ")
        ]
    assert events == [{"event": "job.progress", "document_id": item, "stage": "parsed", "pct": 100}]


def test_upload_acknowledgement_latency(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    """Spec §16.2 target: upload acknowledgement under 1 s p95 (recorded; asserted loosely)."""
    durations = []
    for i in range(20):
        data = f.text_pdf(f"Latency sample {i} " + "x" * 200, pages=20)
        started = time.perf_counter()
        assert upload(client, data, f"sample-{i}.pdf").status_code == 201
        durations.append(time.perf_counter() - started)
    p95 = statistics.quantiles(durations, n=20)[-1]
    with capsys.disabled():
        print(
            f"\nupload acknowledgement p95 = {p95 * 1000:.0f} ms over 20 uploads of a 20-page PDF"
        )
    assert p95 < 2.0


# --- batches (MC4: REQ-4.3-01, PERF-08) --------------------------------------------------------


def batch(client: TestClient, files: list[tuple[str, bytes]]):  # type: ignore[no-untyped-def]
    return client.post(
        "/api/v1/documents/batch",
        files=[("files", (name, data, "application/octet-stream")) for name, data in files],
    )


def test_a_batch_of_100_small_files_gets_a_status_per_file(
    database: Database, env: Env, tenant: Tenant, capsys: pytest.CaptureFixture[str]
) -> None:
    clock = SimulatedClock(START)
    app = create_app(settings=env.settings, engine=env.db.app, clock=clock, object_store=env.store)
    with TestClient(app) as client:
        login = {"email": tenant.email, "password": PASSWORD}
        assert client.post("/api/v1/auth/login", json=login).status_code == 204
        files = [(f"note-{i:03}.txt", f"Week {i} reading notes.".encode()) for i in range(98)]
        files.append(("copy of note-000.txt", files[0][1]))  # the same bytes again
        files.append(("tool.exe", b"MZ\x90\x00" + b"\x00" * 64))  # not a document
        started = time.perf_counter()
        response = batch(client, files)
        elapsed = time.perf_counter() - started
        assert response.status_code == 200, response.text
        body = response.json()
        assert (body["created"], body["duplicates"], body["rejected"]) == (98, 1, 1)
        items = body["items"]
        assert [i["index"] for i in items] == list(range(100))
        assert [i["filename"] for i in items] == [name for name, _ in files]
        assert {i["status"] for i in items[:98]} == {"created"}
        assert all(i["document"]["parse_status"] == "queued" for i in items[:98])
        assert items[98]["status"] == "duplicate"
        assert items[98]["document"]["duplicate_of"] == items[0]["document"]["item_id"]
        assert items[99]["status"] == "rejected" and items[99]["document"] is None
        assert items[99]["error"]["code"] == "unsupported_media_type"
        assert counts(env.db, tenant.user_id) == (98, 98, 98)
        with capsys.disabled():
            print(f"\nbatch of 100 files acknowledged in {elapsed * 1000:.0f} ms")

        # The window held exactly one batch: the next file waits, and nothing is stored.
        refused = batch(client, [("late.txt", b"One more note.")])
        assert refused.status_code == 429
        assert refused.json()["code"] == "rate_limited"
        retry = int(refused.headers["retry-after"])
        assert counts(env.db, tenant.user_id) == (98, 98, 98)
        clock.advance(timedelta(seconds=retry))
        late = batch(client, [("late.txt", b"One more note."), ("later.txt", b"And another.")])
        assert late.status_code == 429  # one token refilled, two files asked for
        assert "this batch of 2" in late.json()["detail"]
        clock.advance(timedelta(seconds=60))
        assert batch(client, [("late.txt", b"One more note.")]).json()["created"] == 1


def test_a_batch_over_100_files_is_refused_and_stores_nothing(
    client: TestClient, env: Env, tenant: Tenant
) -> None:
    files = [(f"n{i}.txt", f"Note {i}".encode()) for i in range(101)]
    refused = batch(client, files)
    assert refused.status_code == 413
    assert refused.json()["code"] == "batch_too_large"
    assert "at most 100 files" in refused.json()["detail"]
    assert counts(env.db, tenant.user_id) == (0, 0, 0)
    empty = client.post("/api/v1/documents/batch", data={"note": "no files"})
    assert empty.status_code == 422
