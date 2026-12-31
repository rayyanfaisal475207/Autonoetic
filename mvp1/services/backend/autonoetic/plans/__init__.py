"""The Planning Agent and plan proposals (MVP3 M3-08; SDS 4.1.11, 6.5.1; REQ-4.13-03, -05,
-11, -16, -17; BR-02; REQ-4.22-08 to -13 for the ``planning`` role; REQ-4.10-05 for plans).

* :mod:`~autonoetic.plans.workflow`: the ``planning`` role in a LangGraph workflow, with
  durable checkpoints in ``agent_checkpoints`` and a confirmation interrupt per decision;
* :mod:`~autonoetic.plans.tools`: the role's read-only tools, through the agent policy gate;
* :mod:`~autonoetic.plans.decompose`: milestone proposals, validated by M3-05;
* :mod:`~autonoetic.plans.store`: ``plan_proposals`` and ``plan_sessions``, proposed until the
  user decides each session; the calendar add as a draft only (WORK_PLAN D-03);
* :mod:`~autonoetic.plans.whynot`: Why-not on the runner-up plan from recorded differences;
* :mod:`~autonoetic.plans.triggers`: when planning runs (REQ-4.13-05);
* :mod:`~autonoetic.plans.requests`: recording a planning trigger, for the goal store and the
  need detector (M3-09's goal needs);
* :mod:`~autonoetic.plans.cleanup`: plans resting on deleted sources (REQ-4.21-06).
"""
