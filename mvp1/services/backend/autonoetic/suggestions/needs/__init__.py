"""Need Detector v1 (MVP3 M3-10; C23; REQ-4.15-01 to -04): the first proactive stage.

* ``base``: what a rule gets and returns, and where rules register;
* ``config``: thresholds and base strengths (``config/proactive/needs-v1.yaml``, all P);
* ``confidence``: rule × evidence × entity confidence and the independence of signals (pure);
* ``evidence`` and ``links``: signals behind references; people and projects of a meeting;
* ``meetings``, ``deadlines``, ``commitments``, ``contradictions``, ``catchup``: the rules;
* ``goals``: the interface M3-09's goal rules fill;
* ``engine``: pre-filters, scores and classifies what the rules found;
* ``store``: the ``need_predictions`` records and their lifecycle;
* ``triggers``: schedule ticks and canonical change events.

"Suggest now" and the session's card run the same engine from ``suggestions/service.py`` when
``AUTONOETIC_NEED_DETECTOR=v1``. MVP 1's detector (``suggestions/detector.py``) stays selectable
until the full pipeline replaces it (REQ-4.15-13).
"""
