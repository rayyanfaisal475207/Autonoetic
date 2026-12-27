"""Canonical tasks from Google Tasks (C32, SRS 4.6; MVP3 M3-02).

* ``normalize``: a Google task resource to the canonical fields; a date-only due stays a date.
* ``sink``: the sync runner's sink: items, tasks, versions, text, events; deletion cancels.
* ``store``: the ``Task`` contract view, versions and ``task.changed``, completion evidence,
  links to goals and milestones.
* ``hooks``: a completion finishes a linked milestone (provider-verified) and is recorded as
  behaviour activity.
* ``service``: the worker's runtime, polls, reconciliation and the account's task lists.
"""
