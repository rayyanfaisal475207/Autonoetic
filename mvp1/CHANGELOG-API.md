# API changelog

Endpoint additions and changes to the backend API (mvp2/README.md §14). The OpenAPI document
is `packages/api-client/openapi.json`; this file says why each change was made. Entries start
with MVP2 2; earlier MVP 2 endpoints are in that document and their epics' evidence files.

## MVP2 2 — conflicts and relationships

- `PUT /api/v1/documents/{item_id}/authority` — body `{"authority_tag": "authoritative" | "normal" | null}`.
  Tags an upload as authoritative (a syllabus), or as normal, or removes the tag, then chooses again the
  current value of every fact the document states. Response: the document, with
  `authority_tag`. 404 when the document isn't the user's; 422 for any other tag value
  (REQ-4.3-17, TC-4.3-07).
- `POST /api/v1/documents` — new optional form field `authority_tag` (`authoritative` or
  `normal`; anything else is 422), the same tag given at upload. Replacing a document keeps its tag.
- `GET /api/v1/documents/{item_id}` and the document list — new field `authority_tag`.
- `POST /api/v1/memory/corrections/{correction_id}/undo` — undoes the user's correction within
  10 minutes: the values it replaced come back and every dependent is re-evaluated. 404 when
  the correction isn't the user's; 409 when the window has passed or the fact has changed
  since (REQ-4.7-16).
- `GET /api/v1/memory/facts` — new fields `undo_correction_id` and `undo_until` on a fact whose
  latest correction can still be undone.
