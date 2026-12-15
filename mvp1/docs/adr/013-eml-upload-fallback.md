# 013 — `.eml` upload as the email fallback, through the same normalizer as Gmail

| Field | Value |
|---|---|
| Status | Proposed (implemented in MVP2 5; to be accepted by both members) |
| Date | 2026-12-14 |
| Deciders | zarshamwaleed, rayyanfaisal475207 |
| Workstream | Platform / Data |
| Related | Assumption A17 and decision D-12 (`mvp2/README.md` §2.2, §4); SRS REQ-4.5-12 (email fallback), REQ-4.5-08 and REQ-4.5-11 (identity observations), SAFE-07; [Gmail checklist](../connectors/gmail-checklist.md), staging step 6; ADR 011 (Gmail) |

## Context

- **The SRS asks for a fallback.** It requires an uploaded-email path when Gmail isn't connected (REQ-4.5-12), but names no format (A17).
- **MVP 1 accepts only PDF, DOCX and TXT.** An email saved as text loses its headers, so it loses the people in it and its place in a thread.
- **Email from either path must mean the same thing.** An email reaching the app through Gmail and through an upload should give the same chunks, the same identity observations and the same thread. Otherwise evaluation results depend on the route, and a message from both routes counts twice.
- **Mail clients and Gmail itself export single messages as `.eml`** (RFC 5322).

## Decision

1. **`.eml` (`message/rfc822`) is the fourth upload type** on `POST /documents`, with the same 50 MB limit as other uploads (`ingestion/inspect.py`).
   - **The type comes from the content**, never the client's Content-Type, and it must agree with the file extension.
   - **An `.eml` must parse as an RFC 5322 message**, with at least a From, Subject or Message-ID header. A file with NUL bytes is refused.
   - **Each part declares its own charset**, so an 8-bit Latin-1 body is valid.
   - **A `.txt` that happens to look like an email stays text.**
2. **One normalizer for both routes** (`autonoetic/email/`): `from_eml` and `from_gmail` both produce a `NormalizedEmail`, and everything after that is shared.
   - **Body:** plain text is preferred over HTML, and HTML is turned into text. Quoted replies and signatures are stripped.
   - **Headers:** From, To and Cc become identity observations. Bcc is never kept.
   - **Canonical text:** the subject, one header paragraph, then the new body. It is parsed, chunked and cited like any upload.
   - **Threading:** messages are threaded by their `Message-ID` headers, so an uploaded reply joins its Gmail thread.
3. **Attachments inside an `.eml` are listed, never read.** Uploading an `.eml` is not a way around Gmail's attachment toggle or its type and size limits.
4. **Uploaded email is untrusted like Gmail.** Its chunks carry `provenance = email`, are wrapped as untrusted for models, and go through the injection detector. A flagged chunk is never an answer's only support.
5. **`.mbox` stays an internal test adapter**, not an upload format.

## Alternatives considered

| Option | Why not chosen |
|---|---|
| `.mbox` upload | One file holds a whole mailbox: there's no per-message consent, the files are large, and the user can't easily choose which messages go in. Kept for tests only. |
| Outlook `.msg` | A proprietary binary (OLE) format; one more parser and attack surface for little gain. Outlook can save as `.eml`. |
| Pasted email text (`.txt`) | Loses headers, so it loses people and threads; already possible as a plain document. |
| Google Takeout import | Whole-mailbox exports; the same consent problem as `.mbox`, and large. |
| A separate email parser for uploads | Two parsers drift apart; parity between routes is the point. |
| Reading attachments from `.eml` | Bypasses the attachment toggle and its limits; attachments can be uploaded as documents themselves. |

## Consequences

- **The parity tests carry the guarantee:**
  - `tests/unit/test_email.py` (`test_eml_and_gmail_give_the_same_message`);
  - `tests/unit/test_parsing.py` (`test_an_eml_upload_parses_like_a_gmail_message`);
  - the integration test `test_gmail_and_an_eml_upload_of_the_same_message_give_the_same_chunks_and_observations`;
  - `tests/integration/test_pipeline.py` (a reply's quote is not indexed).
- **Parity with a real Gmail message** (checklist step 6: download a message as `.eml`, upload it, compare) is still open in the staging proof.
- **Any change to the normalizer changes both routes at once.** That's intended, but every such change needs the parity tests to pass.
- **An uploaded `.eml` is a document, not a mailbox message:**
  - no labels, so label removal and trash don't apply;
  - deleting it is a document deletion, like any upload.
