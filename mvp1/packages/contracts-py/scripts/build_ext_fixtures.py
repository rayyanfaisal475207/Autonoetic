"""Build the shared ext-contract fixtures (extension plan module M02).

python scripts/build_ext_fixtures.py           # write fixtures/ext/*.json
python scripts/build_ext_fixtures.py --check   # exit 1 if the committed fixtures are stale

Every fixture is a JSON document:

    id           file name without .json
    description  what the fixture proves
    contract     the ext-* schema the payload is checked against
    endpoint     "METHOD /ext/v1/..." the payload is sent to
    payload      the request body (metadata events are sent inside a one-event batch)
    expect.schema       "valid" or "invalid" for the Pydantic model
    expect.ajv          the same for the extension's AJV validators; it differs only for
                        cross-field rules that JSON Schema cannot express
    expect.http_status  what the backend answers
    expect.code         ErrorCode of the problem response or of the rejected event, or null
    expect.event_status per-event status inside a batch result, or null
    expect.audit        security audit event the backend must record, or null
    context      backend state the fixture assumes (accepted metadata, tombstones, ...)
    replay       true when the same request is sent twice; the second time every event
                 must come back as "duplicate"

The fixtures are deterministic: fixed times, fixed random bytes, hashes computed here.
"""

import argparse
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from autonoetic_contracts.ext import EXT_CONTRACT_VERSION
from autonoetic_contracts.ids import content_hash, uuid7

OUT = Path(__file__).resolve().parents[1] / "fixtures" / "ext"

EPOCH = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
INSTALL_ID = "3f2b8c1e-5d4a-4e6f-9a7b-1c2d3e4f5a6b"
REDIRECT = "https://jbmbojfpioapmohcmcncpefdggpmknnf.chromiumapp.org/cb"


def at(minutes: int) -> datetime:
    return EPOCH + timedelta(minutes=minutes)


def iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")


def v7(minutes: int, seed: int) -> str:
    return str(uuid7(at(minutes), rand=lambda n: bytes((seed + i) % 256 for i in range(n))))


def v4(seed: int) -> str:
    return str(UUID(int=(seed << 64) | 0x4000_8000_0000_0000, version=4))


ARTICLE_URL = "https://arxiv.org/abs/2501.00001"
ARTICLE_TEXT = (
    "Personal world models keep an evidence-backed, temporal state of a user's goals, "
    "projects and commitments, so an assistant can answer from current facts."
)
DOCS_URL = "https://docs.python.org/3/library/asyncio.html"


def metadata(seed: int, url: str, *, full: bool, **changes: Any) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event_id": v7(60 + seed, seed),
        "event_version": EXT_CONTRACT_VERSION,
        "install_id": INSTALL_ID,
        "consent_epoch": iso(EPOCH),
        "observed_at": iso(at(60 + seed)),
        "visit_session_id": v4(seed),
        "privacy_level": "full" if full else "metadata_only",
        "privacy_rule_ref": {"scope": "site" if full else "default", "rule_version": 3},
        "url_id": content_hash(url),
        "normalized_url": url,
        "domain": url.split("/")[2],
        "title": "Personal World Models" if full else "asyncio — Asynchronous I/O",
        "visit_count_in_session": 1,
        "engagement_active_s": 312 if full else 45,
        "is_revisit": full,
        "importance": {
            "score": 64 if full else 12,
            "components": (
                {"G": 70, "P": 55, "I": 40, "V": 30, "E": 52, "F": 0}
                if full
                else {"G": 0, "P": 10, "I": 20, "V": 25, "E": 3, "F": 0}
            ),
            "weights_version": "extw_1",
        },
        "content_version_id": content_hash(ARTICLE_TEXT) if full else None,
        "processing_state": "queued_content" if full else "metadata_only",
        "retry_count": 0,
    }
    event.update(changes)
    return event


def content(
    seed: int, metadata_event_id: str, text: str = ARTICLE_TEXT, **changes: Any
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "event_id": v7(61 + seed, seed + 100),
        "event_version": EXT_CONTRACT_VERSION,
        "install_id": INSTALL_ID,
        "metadata_event_id": metadata_event_id,
        "observed_at": iso(at(61 + seed)),
        "privacy_level": "full",
        "url_id": content_hash(ARTICLE_URL),
        "content_version_id": content_hash(text),
        "readable_text": text,
        "truncated": False,
        "extraction_method": "readability@0.6.0",
        "language": "en",
    }
    event.update(changes)
    return event


def expect(
    schema: str,
    http_status: int,
    *,
    code: str | None = None,
    event_status: str | None = None,
    audit: str | None = None,
    ajv: str | None = None,
) -> dict[str, Any]:
    return {
        "schema": schema,
        "ajv": ajv or schema,
        "http_status": http_status,
        "code": code,
        "event_status": event_status,
        "audit": audit,
    }


def fixture(
    fid: str,
    description: str,
    contract: str,
    endpoint: str,
    payload: Any,
    expectation: dict[str, Any],
    *,
    context: dict[str, Any] | None = None,
    replay: bool = False,
) -> dict[str, Any]:
    return {
        "id": fid,
        "description": description,
        "contract": contract,
        "endpoint": endpoint,
        "payload": payload,
        "expect": expectation,
        "context": context or {},
        "replay": replay,
    }


BATCH = "POST /ext/v1/events:batch"
CONTENT = "POST /ext/v1/content"


def build() -> list[dict[str, Any]]:
    meta_only = metadata(1, DOCS_URL, full=False)
    full = metadata(2, ARTICLE_URL, full=True)
    accepted_full_id = full["event_id"]
    oversized = "a" * (100 * 1024 + 1)

    return [
        # --- metadata events --------------------------------------------------------------
        fixture(
            "metadata-only-visit",
            "A metadata-only page: URL, title, domain and counters, never content.",
            "ext-metadata-event",
            BATCH,
            meta_only,
            expect("valid", 200, event_status="accepted"),
        ),
        fixture(
            "full-processing-visit",
            "A full-processing page that scored 64 and has content queued.",
            "ext-metadata-event",
            BATCH,
            full,
            expect("valid", 200, event_status="accepted"),
        ),
        fixture(
            "private-level-event",
            "Private pages never produce an event; 'private' is not a wire privacy level.",
            "ext-metadata-event",
            BATCH,
            metadata(3, DOCS_URL, full=False, privacy_level="private"),
            expect("invalid", 422, code="validation_failed"),
        ),
        fixture(
            "metadata-with-readable-text",
            "A metadata event carrying page text is a privacy violation and is audited.",
            "ext-metadata-event",
            BATCH,
            {**meta_only, "readable_text": "Page text that must never be sent here."},
            expect("invalid", 422, code="privacy_violation", audit="privacy_violation"),
        ),
        fixture(
            "metadata-only-with-content-id",
            "A metadata-only page cannot claim queued content.",
            "ext-metadata-event",
            BATCH,
            {**meta_only, "content_version_id": content_hash(ARTICLE_TEXT)},
            expect(
                "invalid", 422, code="privacy_violation", audit="privacy_violation", ajv="valid"
            ),
        ),
        fixture(
            "forbidden-password-field",
            "No password, form, cookie or token field exists in the contract.",
            "ext-metadata-event",
            BATCH,
            {**meta_only, "password": "hunter2"},
            expect("invalid", 422, code="validation_failed"),
        ),
        fixture(
            "stale-consent-epoch",
            "An event from before the device's current consent epoch is rejected, not stored.",
            "ext-metadata-event",
            BATCH,
            metadata(4, DOCS_URL, full=False),
            expect("valid", 200, code="consent_epoch_stale", event_status="rejected"),
            context={"current_consent_epoch": iso(at(30))},
        ),
        fixture(
            "revoked-device",
            "A revoked device gets 403 device_revoked and must stop and purge its queue.",
            "ext-metadata-event",
            BATCH,
            metadata(5, DOCS_URL, full=False),
            expect("valid", 403, code="device_revoked"),
            context={"device_status": "revoked"},
        ),
        fixture(
            "withdrawn-consent",
            "Withdrawn collection consent gets 403 consent_withdrawn.",
            "ext-metadata-event",
            BATCH,
            metadata(6, DOCS_URL, full=False),
            expect("valid", 403, code="consent_withdrawn"),
            context={"consent_status": "withdrawn"},
        ),
        # --- batches ------------------------------------------------------------------------
        fixture(
            "duplicate-batch",
            "Replaying a batch creates nothing new: every event comes back as duplicate.",
            "ext-batch-request",
            BATCH,
            {"events": [metadata(7, DOCS_URL, full=False), metadata(8, ARTICLE_URL, full=True)]},
            expect("valid", 200, event_status="accepted"),
            replay=True,
        ),
        fixture(
            "batch-too-large",
            "A batch holds at most 50 events.",
            "ext-batch-request",
            BATCH,
            {"events": [metadata(10 + i, DOCS_URL, full=False) for i in range(51)]},
            expect("invalid", 422, code="validation_failed"),
        ),
        # --- content ------------------------------------------------------------------------
        fixture(
            "content-for-accepted-visit",
            "Content for an accepted full-processing visit is accepted for processing.",
            "ext-content-event",
            CONTENT,
            content(2, accepted_full_id),
            expect("valid", 202),
            context={"accepted_metadata": [accepted_full_id]},
        ),
        fixture(
            "content-without-metadata",
            "Content whose metadata event was never accepted is refused.",
            "ext-content-event",
            CONTENT,
            content(3, v7(70, 77)),
            expect("valid", 409, code="metadata_missing"),
        ),
        fixture(
            "content-tombstoned",
            "Content the user deleted is not re-ingested.",
            "ext-content-event",
            CONTENT,
            content(4, accepted_full_id),
            expect("valid", 409, code="tombstoned"),
            context={
                "accepted_metadata": [accepted_full_id],
                "tombstones": [content_hash(ARTICLE_TEXT)],
            },
        ),
        fixture(
            "content-oversized",
            "Readable text above 100 KB is refused.",
            "ext-content-event",
            CONTENT,
            content(5, accepted_full_id, text=oversized),
            expect("invalid", 413, code="payload_too_large"),
            context={"accepted_metadata": [accepted_full_id]},
        ),
        fixture(
            "content-hash-mismatch",
            "content_version_id must be the sha256 of readable_text.",
            "ext-content-event",
            CONTENT,
            content(6, accepted_full_id, content_version_id=content_hash("different text")),
            expect("invalid", 422, code="validation_failed", ajv="valid"),
            context={"accepted_metadata": [accepted_full_id]},
        ),
        fixture(
            "content-metadata-only-level",
            "Content is only ever sent for privacy level full.",
            "ext-content-event",
            CONTENT,
            content(7, accepted_full_id, privacy_level="metadata_only"),
            expect("invalid", 422, code="privacy_violation", audit="privacy_violation"),
        ),
        # --- feedback -----------------------------------------------------------------------
        fixture(
            "feedback-save",
            "Save on a page, applied exactly once (the extension asks for page permission "
            "first when the page is metadata-only).",
            "ext-feedback-event",
            "POST /ext/v1/feedback",
            {
                "event_id": v7(90, 1),
                "event_version": EXT_CONTRACT_VERSION,
                "install_id": INSTALL_ID,
                "observed_at": iso(at(90)),
                "feedback_type": "save",
                "target": {"url_id": content_hash(ARTICLE_URL)},
            },
            expect("valid", 200),
            replay=True,
        ),
        fixture(
            "feedback-without-target",
            "Feedback needs a url_id or a memory_id.",
            "ext-feedback-event",
            "POST /ext/v1/feedback",
            {
                "event_id": v7(91, 2),
                "event_version": EXT_CONTRACT_VERSION,
                "install_id": INSTALL_ID,
                "observed_at": iso(at(91)),
                "feedback_type": "ignore",
                "target": {},
            },
            expect("invalid", 422, code="validation_failed", ajv="valid"),
        ),
        # --- disconnect ---------------------------------------------------------------------
        *[
            fixture(
                f"disconnect-{choice.replace('_', '-')}",
                f"Disconnect choice {choice}: existing browser memories become {policy}.",
                "ext-disconnect-request",
                "POST /ext/v1/disconnect",
                {
                    "request_id": v7(100 + i, 10 + i),
                    "choice": choice,
                    "requested_at": iso(at(100 + i)),
                },
                expect("valid", 200),
                context={"expected_retained_data_policy": policy},
            )
            for i, (choice, policy) in enumerate(
                [
                    ("stop_collection", "usable"),
                    ("stop_and_exclude", "excluded"),
                    ("stop_and_delete", "delete_requested"),
                ]
            )
        ],
        # --- deletion -----------------------------------------------------------------------
        *[
            fixture(
                f"deletion-{scope}",
                f"Deletion scope {scope} is accepted and tracked.",
                "ext-deletion-request",
                "POST /ext/v1/deletions",
                {
                    "request_id": v7(110 + i, 20 + i),
                    "scope": scope,
                    "requested_at": iso(at(110 + i)),
                    **fields,
                },
                expect("valid", 202),
            )
            for i, (scope, fields) in enumerate(
                [
                    ("item", {"url_id": content_hash(ARTICLE_URL)}),
                    ("site", {"domain": "arxiv.org"}),
                    ("period", {"period_start": iso(at(0)), "period_end": iso(at(120))}),
                    ("all", {}),
                ]
            )
        ],
        fixture(
            "deletion-site-with-url",
            "Fields must match the deletion scope.",
            "ext-deletion-request",
            "POST /ext/v1/deletions",
            {
                "request_id": v7(120, 30),
                "scope": "site",
                "requested_at": iso(at(120)),
                "domain": "arxiv.org",
                "url_id": content_hash(ARTICLE_URL),
            },
            expect("invalid", 422, code="validation_failed", ajv="valid"),
        ),
        # --- auth ---------------------------------------------------------------------------
        fixture(
            "token-unsupported-contract",
            "An extension speaking an unsupported contract version is told to update.",
            "ext-token-request",
            "POST /ext/v1/oauth/token",
            {
                "grant_type": "authorization_code",
                "code": "mock-code-0123456789abcdef",
                "code_verifier": "v" * 43,
                "redirect_uri": REDIRECT,
                "install_id": INSTALL_ID,
                "ext_version": "0.1.0",
                "contract_version": "2.0.0",
            },
            expect("valid", 409, code="contract_unsupported"),
        ),
        fixture(
            "token-password-grant",
            "Only the PKCE authorization-code and refresh-token grants exist.",
            "ext-token-request",
            "POST /ext/v1/oauth/token",
            {"grant_type": "password", "username": "user@example.org", "password": "hunter2"},
            expect("invalid", 422, code="validation_failed"),
        ),
    ]


def render() -> dict[str, str]:
    files: dict[str, str] = {}
    for item in build():
        files[f"{item['id']}.json"] = (
            json.dumps(item, indent=2, sort_keys=False, ensure_ascii=False) + "\n"
        )
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if committed fixtures are stale")
    args = parser.parse_args(argv)
    expected = render()
    if args.check:
        stale = sorted(
            name
            for name, text in expected.items()
            if not (OUT / name).is_file() or (OUT / name).read_text(encoding="utf-8") != text
        )
        stale += sorted(p.name for p in OUT.glob("*.json") if p.name not in expected)
        if stale:
            print("ext fixtures are stale; run scripts/build_ext_fixtures.py:", file=sys.stderr)
            for name in stale:
                print(f"  {name}", file=sys.stderr)
            return 1
        print(f"ext fixtures: {len(expected)} files are up to date")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        if old.name not in expected:
            old.unlink()
    for name, text in expected.items():
        (OUT / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {len(expected)} ext fixtures to {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
