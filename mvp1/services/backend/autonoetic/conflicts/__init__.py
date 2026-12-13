"""Contradiction review: conflict cards built from conflict groups (MVP2 7; SRS REQ-4.11-07,
REQ-4.19-03; test plan TC-4.11-05).

``world_state.conflicts`` (MVP2 2) records every episode in which a fact had competing values
and how it was decided. This package turns those records into what the user reviews:

* ``cards``: one card per fact, built from its latest conflict group: each version's value,
  source, authority, time and evidence, the current selection and its reason code, the earlier
  episodes and the user's earlier answers;
* ``resolve``: keep, choose other or mark both wrong. Every answer becomes a ``user_correction``
  through the world-state service (``apply_correction``): a new user-confirmed version that is
  current, every other version kept in the history as superseded, a ``fact_corrections`` row so
  it can be undone within ten minutes, and a ``conflict_resolutions`` row naming the card.

No value is ever overwritten silently, and no answer deletes a version.
"""
