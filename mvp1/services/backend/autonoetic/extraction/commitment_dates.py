"""A commitment's due date is also a ``due_date`` claim (part of the email section v1, M11).

The DS2 rule and the prompt say a due date inside a commitment ("I will send the chapter by
Friday 13 March") is also a ``due_date`` claim. Asked to list every "I will ..." sentence as a
commitment, the small model puts the date in the commitment's ``due_text`` and drops the
claim. This adds it, from the model's own commitment: the date text must be inside the
commitment's quote (the verifier checks it again, as for any claim), the subject is the
commitment's owner, and nothing is added when a claim already gives that date in that quote
or when the commitment has no owner. Applied to emails when the email section is on, so no
document's extraction changes.
"""

from autonoetic_contracts.extraction import Predicate

from autonoetic.extraction.draft import DraftClaim, DraftExtraction


def _key(text: str | None) -> str:
    return " ".join((text or "").casefold().split())


def add_commitment_dates(draft: DraftExtraction) -> DraftExtraction:
    stated = [(_key(c.quote), _key(c.date_text)) for c in draft.claims if c.date_text]
    entities = {e.ref for e in draft.entities}
    added: list[DraftClaim] = []
    for commitment in draft.commitments:
        quote, due = _key(commitment.quote), _key(commitment.due_text)
        if not due or commitment.owner not in entities or due not in quote:
            continue
        if any(d == due and (q in quote or quote in q) for q, d in stated):
            continue  # a claim already gives that date there
        stated.append((quote, due))
        added.append(
            DraftClaim(
                origin="deterministic",
                subject=str(commitment.owner),
                predicate=Predicate.DUE_DATE,
                date_text=commitment.due_text,
                date_iso=commitment.due_iso,
                chunk=commitment.chunk,
                quote=commitment.quote,
                confidence=commitment.confidence,
            )
        )
    if not added:
        return draft
    return draft.model_copy(update={"claims": [*draft.claims, *added][:200]})
