"""MVP 3 evaluation (M3-20): condition D and its ablations, the multi-week replay on the
simulated clock, the stage scorers E14, E17–E20, E22 and E23, and TC-SAFE-02 on every run.

* ``world``: a built world's MVP 3 parts (gold, profile, goals, activity, calendar);
* ``records``: what a run records per stage, the shape every scorer reads;
* ``conditions``: D, D−graph, D−feedback, D−temporal and their reference systems;
* ``replay``: the multi-week replay that drives a system tick by tick;
* ``product_timing``: the product's Timing Engine (M3-12) on gold upstream records;
* ``adapters``: the M3-00 contracts (``NeedPrediction``, ``SuggestionCandidate``,
  ``TimingDecision``, ``PlanProposal``, ``NotificationSchedule``) mapped to records;
* ``stages``: which proactive stage is on ``main`` and which is ``not_available``;
* ``invariants``: the six safety invariants (TC-SAFE-02);
* ``run``: the model-free run (``python -m autonoetic_eval.mvp3``).
"""
