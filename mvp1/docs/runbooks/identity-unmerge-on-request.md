# Runbook — Identity unmerge on request

| Field | Value |
|---|---|
| Owner | Muhammad Rayyan Faisal (`rayyanfaisal475207`) |
| Backup owner | Zarsham Waleed (`zarshamwaleed`) |
| Applies to | MVP2 1 identity resolution (C14; REQ-4.8-05, REQ-4.8-12): merges, unmerges and person deletion; `identity` route class |
| Last walked through | 2026-12-13, against testcontainers (`tests/integration/test_identity_merge.py`, `test_identity_api.py`, `test_identity_concurrency.py`) and the browser tests (`apps/web/e2e/people.spec.ts`); not yet on a running stack |

A user says two people were wrongly put together ("Ali Khan the TA and Ali Khan from my group are shown as one person") and asks for them to be separated.

How people become one in MVP2 1 (ADR 010):

- **A merge** is always a user decision: "Same person" in People → Review, or `POST /entities/{id}/merge`. It writes an append-only `identity_decisions` row (`merge`, `USER_SAME` or `USER_MERGE`) and an `entity_redirects` row from the person merged away to the one kept. Nothing is moved: aliases, facts, commitments and proposals keep their entity ID and every read follows the redirect. **An unmerge deletes the redirect, so the person gets back exactly what they had.**
- **A link** is automatic and is not a merge: a mention whose exact, non-role address an existing person already holds is added to that person (`link`, `EMAIL_EXACT`), and the same shared-mailbox address links to the same mailbox (`ROLE_MAILBOX_SAME_ADDRESS`). There is no redirect, so there is nothing to unmerge (see *Recovery*, case C).
- The system never merges on a name, never merges a shared mailbox with a person and never merges the user's own entity away (the hard rules have named tests, see `mvp2/evidence/identity-progress.md`).

## Symptoms and detection

- A user report (support e-mail or in person): one person page shows two people's names, addresses or facts.
- On the person page (`/people/{id}`): *Merged into this person* lists who was merged in, and *Merge history* says why ("Merged: you said they are the same person").
- No alert fires: a wrong merge is the user's own decision, and a wrong link follows an exact shared address.

## Immediate actions

1. **The user can undo a merge themselves.** Ask them to open the person, find the wrong entry under *Merged into this person* and choose **Unmerge**, then confirm. Nothing else is needed: their pair is recorded as "Different people", so they are never suggested again. This is case A below and covers every merge in v1.
2. Only when they can't (the page fails, the merge is not listed, or they ask the team to do it) continue with *Diagnosis*. Act only for the user who asked, with their user ID from the support request; never look at another user's rows.
3. Never edit `entity_redirects`, `entity_aliases` or `identity_decisions` by hand: decisions are append-only (the isolation suite checks it), and a hand-deleted redirect skips the outbox event, the pair record and the history entry.

## Diagnosis

Run as the table owner on the user's rows only (`:user` is the reporting user's ID; `:entity` the person they named, from the URL of the person page they were on).

The person and who is merged into them, through redirects:

```sql
SELECT e.id, e.display_name, e.status, e.is_self, r.to_entity_id, r.decision_id, r.created_at
FROM entities e LEFT JOIN entity_redirects r ON r.from_entity_id = e.id
WHERE e.user_id = :user AND entity_canonical_id(e.id) = entity_canonical_id(:entity);
```

Why each one is there (newest first):

```sql
SELECT id, decision, reason_code, actor, entity_ids, policy_version, created_at
FROM identity_decisions
WHERE user_id = :user AND entity_ids && ARRAY(
  SELECT id FROM entities WHERE user_id = :user
  AND entity_canonical_id(id) = entity_canonical_id(:entity))
ORDER BY created_at DESC;
```

Which source gave each name and address:

```sql
SELECT a.entity_id, a.alias_type, a.value_display, a.source_type, a.origin, a.role,
       a.verified, a.is_role_account, a.source_item_id, a.observed_at
FROM entity_aliases a
WHERE a.user_id = :user AND entity_canonical_id(a.entity_id) = entity_canonical_id(:entity)
ORDER BY a.alias_type, a.value_normalized;
```

Then decide which case it is:

- **A — a merge** (a `merge` decision, a redirect from the wrong person): unmerge it.
- **B — merged twice over** (A was merged into B, then B into C): every redirect is its own decision; unmerge the one that is wrong, the others stay.
- **C — no redirect, one entity**: the two people share an exact address (a shared family or project address, an address reused by two people) and were linked by `EMAIL_EXACT`. There is no merge to undo.

## Recovery and verification

**Case A or B — unmerge.** Preferred: the user does it on the person page (*Immediate actions*). If the team must do it, use the product's own code path in one transaction as that user, so the decision, the pair record and the `entity.unmerged` outbox event are written exactly as the route writes them:

```python
from datetime import UTC, datetime
from uuid import UUID

from autonoetic.config import get_settings
from autonoetic.db.engine import make_engine, tenant_transaction
from autonoetic.identity.merge import unmerge_entity

engine = make_engine(
    get_settings().database_url
)  # the API role: row-level security applies
user, merged_away = UUID("..."), UUID("...")  # from the request and the redirect query
with tenant_transaction(engine, user) as session:
    unmerge_entity(session, user, merged_away, datetime.now(UTC), actor="system")
```

`actor="system"` records `SYSTEM_UNMERGE` (the history shows "Separated"); the route records `USER_UNMERGE`. `MergeError("not_merged")` means there is no redirect from that entity: re-check the case. The call takes the user's identity lock first (`identity.lock`), so it waits for any resolution running for that user and never races a sync.

Verify:

1. the redirect query returns no row from the merged-away person, and both people are `active`;
2. the newest decision is `unmerge` with `reverses_decision_id` pointing at the merge;
3. `identity_candidates` has the pair as `separate`. After the user's own unmerge it is answered "Different people" and never asked again; after a team unmerge (`decided_by = 'system'`, no answer) new evidence in the review band can ask the user about it again, which lets them say "Different people" themselves;
4. both person pages show their own names, addresses and facts (`GET /entities/{id}` for each), exactly as before the merge: the property test `test_identity_merge.py` checks this for 24 seeded merge sequences;
5. an `entity.unmerged` event is in `outbox_events`; once MVP2 3's projector runs, the graph follows it.

**Case C — a shared exact address.** v1 cannot split one entity's aliases, and doing it by hand would break the append-only history. Tell the user what happened, then offer what the product supports:

- delete the person (person page → **Delete**): everything cited about them goes, and the address is tombstoned so it is not learned again; the people are then learned again only from names, which never merge on their own;
- or keep them as one and correct individual facts on the Memory pages.

Record the case in the open items of `mvp2/evidence/identity-progress.md`: a "split an address" action is a policy v2 question (ADR 010).

## Escalation

- Any sign that a merge, link or review pair joins **two users'** people is a cross-user exposure: high severity, follow the incident process at once. Candidates and redirects are under row-level security and the isolation suite checks them, so this should be impossible.
- An unmerge that does not restore every reference (verification step 4 fails) is a data-integrity bug in `identity/merge.py`: stop further unmerges for that user, keep the decision rows, and open an issue with the decision IDs (no names or addresses in the issue).
- A request to erase the person entirely is a deletion request, not an unmerge: person deletion (REQ-4.8-12) with zero residue, verified by its `deletion_requests` report.
