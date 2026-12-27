"""Planning engine (C22, MVP3 M3-06): availability, slack and the session scheduler.

Pure functions, no model call, no storage (SDS 4.3.6; REQ-4.13-06 to -10). The Planning
Agent (M3-08) builds a :class:`~autonoetic.planning.model.PlanningRequest` from the user's
current state, calls :func:`~autonoetic.planning.scheduler.plan`, checks the result with
:func:`~autonoetic.planning.check.violations` and stores it as ``PlanProposal v1``
(:func:`~autonoetic.planning.proposal.to_proposal`).
"""
