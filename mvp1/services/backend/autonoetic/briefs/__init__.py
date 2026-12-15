"""Meeting and project preparation (MVP2 8, C18; SRS REQ-4.12-01 to REQ-4.12-17).

"Prepare me" builds a ``MeetingBrief`` v1 with a **typed pipeline** (ADR 005, A22), the main
plan's twelve steps:

1. authorize the sources for the ``planning`` purpose (none allowed: refuse with a reason);
2. resolve the meeting: the event, its attendees as canonical people and the linked project
   (explicit link, a shared ``works_on`` of two or more participants, or a keyword match, each
   with a confidence); no project: organise by participants and ask which project it is;
3. the previous-meeting window: the series' previous instance, else the last event within 60
   days with at least half the participants and the same project, else 30 days;
4. slot retrieval: ``meeting``, ``participants``, ``project_state``, ``changes_since_last``,
   ``commitments``, ``deadlines``, ``documents`` and ``open_questions``, each with a status;
5. change detection: fact versions created in the window (before → after, both cited) and new
   document versions;
6. commitments from the table that touch the participants, the project or its documents;
7. contradictions: open conflict groups on the brief's facts become questions;
8. sufficiency: ``meeting`` plus ``project_state`` or ``documents``, else a minimal brief with
   explicit gaps;
9. generation (prompt ``meeting-brief`` v1 on the ``brief`` route); a model failure gives a
   template brief built from the structured slots;
10. grounding: unsupported items removed and generation retried once, then only the
    structured sections are kept; every evidence ID is checked for the planning purpose, so no
    item comes from a source that may not be used;
11. delivery: "Prepare me" at once; the background trigger pre-generates for events in the
    next 24 h, delivered at T−2 h through Suggestion v0 (``suggestions``);
12. feedback: section usefulness, citation relevance, convincing, something missing.

Steps 1–8 run in a read-only tenant transaction with the agents' write guards
(:func:`autonoetic.agents.policy.read_only_session`), so the pipeline can't write canonical
data. Each brief is an ``agent_runs`` row (workflow ``meeting_brief``) under the agents' run
limits (:data:`autonoetic.agents.limits.LIMITS`), without an agent role.

The brief prompts measured in M12/M13 (``brief/v1`` and ``brief/v2``, ``briefs.prompt``) and
the brief judge (``judge_brief/v1`` and ``v2``, ``briefs.judge``) are versioned beside them.
"""
