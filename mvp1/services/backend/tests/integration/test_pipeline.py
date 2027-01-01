"""MVP1 3 pipeline: upload → outbox → parse → chunks (+ keyword index) → Chroma, end to end.

Runs the real relay and dispatcher synchronously (no Celery), the real PostgreSQL roles and a
real Chroma server. The deterministic hashing embedder stands in for the embedding model.
"""

import statistics
import time
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from autonoetic_contracts.enums import DataClass
from sqlalchemy import text

from autonoetic.clock import SimulatedClock
from autonoetic.db.engine import tenant_transaction
from autonoetic.ingestion.objects import FilesystemObjectStore
from autonoetic.ingestion.service import add_version, upload_document
from autonoetic.policy.context import AuthContext
from autonoetic.projection.embeddings import HashingEmbedder
from autonoetic.projection.reconcile import rebuild_user, reconcile_user
from autonoetic.projection.vector_store import ChromaVectorStore, chunk_collection
from autonoetic.projections.relay import relay_once
from autonoetic.workers.dispatch import WorkerDeps, dispatch
from tests import docs_fixtures as f
from tests.integration.helpers import START, Database, Tenant, make_tenant, owner_rows

pytestmark = pytest.mark.integration

SYLLABUS_V1 = [
    ["COURSE OUTLINE", "CS-401 Machine Learning, Spring 2026.", "Instructor: Dr. Ayesha Malik."],
    [
        "ASSESSMENT",
        "Midterm exam: 10 March 2026 (25%).",
        "Final exam: 12 May 2026 in Hall B (40%).",
    ],
]
SYLLABUS_V2 = [
    SYLLABUS_V1[0],
    [
        "ASSESSMENT",
        "Midterm exam: 10 March 2026 (25%).",
        "Final exam: 19 May 2026 in Hall C (40%).",
    ],
]


class Pipeline:
    def __init__(self, database: Database, chroma_url: str, root: Path) -> None:
        self.db = database
        self.clock = SimulatedClock(START)
        self.objects = FilesystemObjectStore(root)
        self.vectors = ChromaVectorStore(chroma_url)
        self.embedder = HashingEmbedder()
        self.deps = WorkerDeps(database.sync, self.objects, self.vectors, self.embedder, self.clock)
        self.ran: list[str] = []

    def ctx(self, tenant: Tenant) -> AuthContext:
        return AuthContext(tenant.user_id, tenant.user_id, DataClass.SYNTHETIC)

    def drain(self) -> None:
        """Relay outbox events to the dispatcher until nothing is left (parse, then project)."""
        for _ in range(10):
            self.clock.advance(timedelta(seconds=1))
            result = relay_once(
                self.db.relay,
                lambda e: self.ran.extend(dispatch(self.deps, e)),
                now=self.clock.now(),
            )
            if result.published == 0:
                return
        raise AssertionError("outbox did not drain")

    def collection(self, tenant: Tenant) -> str:
        return chunk_collection(tenant.user_id, self.embedder.model_version)


@pytest.fixture
def pipe(database: Database, chroma_url: str, tmp_path: Path) -> Pipeline:
    # The relay correctly publishes every user's events; mark events left by other test
    # modules as published so each test sees only its own.
    with database.owner.begin() as conn:
        conn.execute(
            text("UPDATE outbox_events SET published_at = now() WHERE published_at IS NULL")
        )
    return Pipeline(database, chroma_url, tmp_path / "objects")


@pytest.fixture
def tenant(database: Database) -> Tenant:
    return make_tenant(database.app, START, label="pipe")


def _version(
    pipe: Pipeline, item_id: UUID, version_no: int = 1
) -> tuple[str, bool, str | None, int]:
    row = owner_rows(
        pipe.db,
        "SELECT v.parse_status, v.searchable, v.error_code, (SELECT count(*) FROM chunks c WHERE c.document_version_id = v.id)"
        " FROM document_versions v WHERE v.source_item_id = :i AND v.version_no = :n",
        i=item_id,
        n=version_no,
    )[0]
    return row[0], row[1], row[2], row[3]


def test_upload_is_parsed_chunked_indexed_and_projected(pipe: Pipeline, tenant: Tenant) -> None:
    item = upload_document(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        f.pdf_lines(SYLLABUS_V1),
        "syllabus.pdf",
        now=START,
    )
    pipe.drain()
    assert sorted(pipe.ran) == [
        "behaviour_trigger",  # an upload is no approved activity source: it does nothing
        "brief_refresher",
        "chroma_projector",
        "extractor",
        "need_detector",  # v1, the default since M3-26: a change is a detection pass
        "parser",
        "planning_trigger",  # an upload is no calendar event: it plans nothing
    ]
    status, searchable, error, chunk_count = _version(pipe, item.item_id)
    assert (status, searchable, error) == ("parsed", True, None) and chunk_count >= 1

    chunks = owner_rows(
        pipe.db,
        "SELECT id, text, char_start, char_end, text_hash FROM chunks WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert any("12 May 2026" in c.text for c in chunks)
    ids = pipe.vectors.list_ids(pipe.collection(tenant))
    assert ids == {str(c.id) for c in chunks}
    stored = pipe.vectors.get(pipe.collection(tenant), sorted(ids))
    meta = next(iter(stored.values()))[1]
    assert (
        meta["user_id"] == str(tenant.user_id) and meta["embedding_model_version"] == "hash-v1-256"
    )
    assert "text" not in meta  # Chroma never stores chunk text
    refs = owner_rows(
        pipe.db, "SELECT status FROM embedding_refs WHERE user_id = :u", u=tenant.user_id
    )
    assert {r[0] for r in refs} == {"projected"} and len(refs) == len(chunks)


def test_an_eml_upload_is_parsed_and_chunked_without_its_quote(
    pipe: Pipeline, tenant: Tenant
) -> None:
    """The email fallback (REQ-4.5-12, A17) goes through the same pipeline as any upload."""
    eml = (
        b"From: Sara Ahmed <sara.ahmed@example.com>\r\n"
        b"To: Ali Khan <ali.khan@example.com>\r\n"
        b"Subject: Vendor quote\r\n"
        b"Date: Tue, 6 Jan 2026 10:00:00 +0000\r\n"
        b"Message-ID: <quote-1@example.com>\r\n\r\n"
        b"I will send the vendor quote by Thursday 8 January.\r\n\r\n"
        b"On Mon, 5 Jan 2026, Ali Khan wrote:\r\n"
        b"> Can you get the quote from Brightline?\r\n"
    )
    item = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), eml, "vendor-quote.eml", now=START
    )
    pipe.drain()
    assert "parser" in pipe.ran and "chroma_projector" in pipe.ran
    status, searchable, error, chunk_count = _version(pipe, item.item_id)
    assert (status, searchable, error) == ("parsed", True, None) and chunk_count >= 1
    texts = " ".join(
        c.text
        for c in owner_rows(pipe.db, "SELECT text FROM chunks WHERE user_id = :u", u=tenant.user_id)
    )
    assert "vendor quote by Thursday 8 January" in texts
    assert "Brightline" not in texts  # the quoted earlier message is not indexed again
    mime = owner_rows(
        pipe.db,
        "SELECT a.mime FROM document_versions v JOIN artifacts a ON a.id = v.artifact_id"
        " WHERE v.source_item_id = :i",
        i=item.item_id,
    )[0][0]
    assert mime == "message/rfc822"


def test_keyword_index_finds_chunks_for_the_tenant_only(
    pipe: Pipeline, tenant: Tenant, database: Database
) -> None:
    other = make_tenant(database.app, START, label="pipe-other")
    upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "s.pdf", now=START
    )
    upload_document(pipe.db.app, pipe.objects, pipe.ctx(other), f.TXT_UTF8, "note.txt", now=START)
    pipe.drain()
    query = "SELECT count(*) FROM chunks WHERE tsv @@ websearch_to_tsquery('english', :q)"
    with tenant_transaction(database.app, tenant.user_id) as session:
        assert session.execute(text(query), {"q": "final exams"}).scalar_one() >= 1  # stemmed
        assert (
            session.execute(text(query), {"q": "Ali Khan Thursday"}).scalar_one() == 0
        )  # other user's note
    with tenant_transaction(database.app, other.user_id) as session:
        assert session.execute(text(query), {"q": "Ali Khan Thursday"}).scalar_one() == 1
    assert pipe.collection(tenant) != pipe.collection(other)


def test_idf_keyword_rank_lets_rarer_words_outrank_a_repeated_name(
    pipe: Pipeline, tenant: Tenant, database: Database
) -> None:
    """``keyword_rank`` "idf" (R8): a project name the question repeats from many chunks no
    longer outranks the one chunk with the rarer words asked about. Made-up text; the failure
    class is DEV-03 l008's (the consent form never names the dissertation)."""
    from autonoetic.retrieval.query import plan_query
    from autonoetic.retrieval.retrievers import keyword_chunks

    name = "Harbor booking app: a shared ferry planner"
    notes = [
        f"{name}\n\n{name} sprint notes: the {name} backlog is groomed on Mondays.",
        f"{name}\n\nRisks for the {name}: the payment provider may slip.",
        f"{name}\n\nThe {name} demo is in the main hall.",
        "Rider Survey Consent\n\nSigned forms are kept for two years. Study contact: Dr. Lina Park.",
    ]
    for i, body in enumerate(notes):
        upload_document(
            pipe.db.app, pipe.objects, pipe.ctx(tenant), body.encode(), f"n{i}.txt", now=START
        )
    pipe.drain()
    plan = plan_query(
        f"Who is the rider survey contact for {name}?", now=START, timezone="Asia/Karachi"
    )
    with tenant_transaction(database.app, tenant.user_id) as session:
        consent = session.execute(
            text("SELECT id FROM chunks WHERE text LIKE '%Rider Survey%'")
        ).scalar_one()
        cover = [c.id for c in keyword_chunks(session, plan)]
        idf = [c.id for c in keyword_chunks(session, plan, rank="idf")]
    assert idf[0] == consent and cover.index(consent) > 0
    assert sorted(map(str, idf)) == sorted(map(str, cover))  # the same chunks, reordered


def test_roman_urdu_uses_the_simple_dictionary(pipe: Pipeline, tenant: Tenant) -> None:
    upload_document(pipe.db.app, pipe.objects, pipe.ctx(tenant), f.TXT_UTF16, "ur.txt", now=START)
    pipe.drain()
    row = owner_rows(
        pipe.db, "SELECT language, tsv::text FROM chunks WHERE user_id = :u", u=tenant.user_id
    )[0]
    assert row[0] == "ur-Latn" and "'hai'" in row[1]  # not removed as an English stop word


def test_replacement_keeps_old_version_chunks_and_adds_new_ones(
    pipe: Pipeline, tenant: Tenant
) -> None:
    v1 = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.pdf_lines(SYLLABUS_V1), "s.pdf", now=START
    )
    pipe.drain()
    add_version(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        v1.item_id,
        f.pdf_lines(SYLLABUS_V2),
        "s2.pdf",
        now=START,
    )
    pipe.drain()
    assert _version(pipe, v1.item_id, 1)[3] >= 1 and _version(pipe, v1.item_id, 2)[3] >= 1
    texts = [
        r[0]
        for r in owner_rows(pipe.db, "SELECT text FROM chunks WHERE user_id = :u", u=tenant.user_id)
    ]
    assert any("12 May" in t for t in texts) and any("19 May" in t for t in texts)  # history kept
    total = owner_rows(pipe.db, "SELECT count(*) FROM chunks WHERE user_id = :u", u=tenant.user_id)[
        0
    ][0]
    assert len(pipe.vectors.list_ids(pipe.collection(tenant))) == total


def test_redelivered_events_change_nothing(pipe: Pipeline, tenant: Tenant) -> None:
    upload_document(pipe.db.app, pipe.objects, pipe.ctx(tenant), f.docx(), "c.docx", now=START)
    events = []
    relay_once(pipe.db.relay, events.append, now=START)
    for event in events * 3:  # the same event delivered three times
        dispatch(pipe.deps, event)
    pipe.drain()
    redelivered = []
    with pipe.db.owner.begin() as conn:  # make the relay publish everything again
        conn.execute(
            text("UPDATE outbox_events SET published_at = NULL WHERE user_id = :u"),
            {"u": tenant.user_id},
        )
    relay_once(pipe.db.relay, redelivered.append, now=START)
    assert all(dispatch(pipe.deps, e) == [] for e in redelivered)  # offsets skip them
    assert (
        owner_rows(pipe.db, "SELECT count(*) FROM chunks WHERE user_id = :u", u=tenant.user_id)[0][
            0
        ]
        == 1
    )
    assert len(pipe.vectors.list_ids(pipe.collection(tenant))) == 1


def test_parse_failures_and_documents_without_text_are_visible(
    pipe: Pipeline, tenant: Tenant
) -> None:
    blank = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.blank_pdf(2), "blank.pdf", now=START
    )
    broken = upload_document(
        pipe.db.app, pipe.objects, pipe.ctx(tenant), f.text_pdf("x" * 30), "b.pdf", now=START
    )
    key = owner_rows(
        pipe.db, "SELECT object_key FROM artifacts WHERE source_item_id = :i", i=broken.item_id
    )[0][0]
    pipe.objects.put(key, f.corrupt_pdf())  # stored bytes became unreadable
    pipe.drain()
    assert _version(pipe, blank.item_id)[:3] == ("parsed", False, "no_text")
    assert _version(pipe, broken.item_id)[:3] == ("failed", False, "parse_error")


def test_reconciliation_repairs_drift_and_rebuild_reproduces_the_index(
    pipe: Pipeline, tenant: Tenant
) -> None:
    upload_document(
        pipe.db.app,
        pipe.objects,
        pipe.ctx(tenant),
        f.pdf_lines(SYLLABUS_V1 * 3),
        "long.pdf",
        now=START,
    )
    upload_document(pipe.db.app, pipe.objects, pipe.ctx(tenant), f.TXT_UTF8, "n.txt", now=START)
    pipe.drain()
    collection = pipe.collection(tenant)
    original = pipe.vectors.get(collection, sorted(pipe.vectors.list_ids(collection)))
    clean = reconcile_user(
        pipe.db.sync, pipe.vectors, pipe.embedder, user_id=tenant.user_id, now=START
    )
    assert (clean.missing, clean.stale, clean.orphaned) == (0, 0, 0)

    victim = sorted(original)[0]
    pipe.vectors.delete(collection, [victim])  # missing vector
    pipe.vectors.upsert(
        collection,
        ["00000000-0000-0000-0000-000000000000"],
        [[0.0] * 255 + [1.0]],
        [{"content_hash": "x"}],
    )  # orphan
    stale_id = sorted(original)[-1]
    vector, meta = original[stale_id]
    pipe.vectors.upsert(
        collection, [stale_id], [vector], [{**meta, "content_hash": "sha256:" + "0" * 64}]
    )  # stale
    result = reconcile_user(
        pipe.db.sync, pipe.vectors, pipe.embedder, user_id=tenant.user_id, now=START
    )
    assert (result.missing, result.stale, result.orphaned) == (1, 1, 1)
    assert pipe.vectors.get(collection, sorted(pipe.vectors.list_ids(collection))) == original
    # Both runs share the simulated timestamp, so compare the set of recorded runs.
    runs = owner_rows(
        pipe.db,
        "SELECT missing, stale, orphaned FROM reconciliation_runs WHERE user_id = :u",
        u=tenant.user_id,
    )
    assert sorted(tuple(r) for r in runs) == [(0, 0, 0), (1, 1, 1)]

    assert rebuild_user(
        pipe.db.sync, pipe.vectors, pipe.embedder, user_id=tenant.user_id, now=START
    ) == len(original)
    assert (
        pipe.vectors.get(collection, sorted(pipe.vectors.list_ids(collection))) == original
    )  # rebuild equals original


# --- PERF-06: processing time of a long text document -------------------------------------

TOPICS = ("the thesis proposal", "the lab schedule", "the reading list", "the ethics form")


def _long_document(seed: int, pages: int = 100) -> bytes:
    """A synthetic text PDF: every page different, about 30 lines of ordinary prose."""
    return f.pdf_lines(
        [
            [
                f"Page {p} of document {seed}. Week {p % 14 + 1} notes on {TOPICS[(p + i) % 4]},"
                f" item {i}: the group agreed step {p * 31 + i} is due before meeting {i + p}."
                for i in range(30)
            ]
            for p in range(1, pages + 1)
        ]
    )


def test_processing_time_of_a_100_page_text_document(
    pipe: Pipeline, tenant: Tenant, capsys: pytest.CaptureFixture[str]
) -> None:
    """PERF-06 (Spec §16.2): a 100-page text document is processed (parsed, chunked, every
    chunk embedded, searchable) within 2 minutes p95. Recorded like the upload test; measured
    on the development embedder, so the number is the pipeline's own cost, not a model's."""
    durations, chunks = [], []
    for seed in range(5):
        data = _long_document(seed)
        started = time.perf_counter()
        item = upload_document(
            pipe.db.app, pipe.objects, pipe.ctx(tenant), data, f"long-{seed}.pdf", now=START
        )
        pipe.drain()
        durations.append(time.perf_counter() - started)
        row = owner_rows(
            pipe.db,
            "SELECT v.page_count, v.searchable, (SELECT count(*) FROM chunks c"
            " WHERE c.document_version_id = v.id) AS chunks FROM document_versions v"
            " WHERE v.source_item_id = :i",
            i=item.item_id,
        )[0]
        assert (row.page_count, row.searchable) == (100, True)
        chunks.append(row.chunks)
    p95 = statistics.quantiles(durations, n=20, method="inclusive")[-1]
    with capsys.disabled():
        print(
            f"\n100-page document processed p95 = {p95:.1f} s over {len(durations)} documents"
            f" ({min(chunks)}-{max(chunks)} chunks each)"
        )
    assert p95 < 120.0
