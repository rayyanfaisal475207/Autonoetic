"""Commitments (MVP2 7; SRS REQ-4.12-08, REQ-4.19-04, REQ-4.19-05).

Extraction proposes a commitment with an ``owner_confidence`` (``memory/commitments.py`` stores
it). This package decides what the user sees and what may follow from it:

* ``owner``: the owner policy. An owner below the confidence threshold, or none at all, is
  ``uncertain`` and is never assigned silently: only the user's confirmation settles it.
* ``actions``: the user's confirmation point (owner and due date), "Not mine", "awaiting
  others" and status changes, each audited.
* ``views``: the state shown for a commitment (``owner_unclear``, ``mine``,
  ``awaiting_others``, ``not_mine``) and whether a reminder may ever be made for it.

Nothing here contacts anyone. A commitment someone else owes is tracked for the user only
("awaiting others"); there is no message, email, invitation or notification to a third party,
and no outbound network call at all (``tests/unit/test_no_outbound.py`` checks the imports).
"""
