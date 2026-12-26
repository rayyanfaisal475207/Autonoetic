"""Goals, milestones, checkpoints and the onboarding interview (C22, SRS 4.13; MVP3 M3-05).

* ``rules``: pure checks and dates: milestone validation with a reason per rejection
  (REQ-4.13-03), the milestone state machine, overdue.
* ``store``: the goal state machine and its append-only history (REQ-4.13-01, -02).
* ``milestones``: adding, editing, confirming and finishing milestones.
* ``checkpoints``: the questions at a session's end and a milestone's due date (REQ-4.13-12),
  the check-in raised when a date passes (REQ-4.13-13), and provider-verified completion from
  a linked task.
* ``offers``: goals found in the user's sources, offered for confirmation.
* ``onboarding``: the skippable interview (REQ-4.13-04).
* ``cleanup``: what goes when a source a goal rests on is deleted (REQ-4.21-06).

A status changes only in ``store.change_status``, ``store.confirm_goal`` and
``milestones.set_status`` (the user), by an answered checkpoint (the user) and in
``checkpoints.complete_from_provider`` (verified provider state). Nothing derives a status from
a date.
"""
