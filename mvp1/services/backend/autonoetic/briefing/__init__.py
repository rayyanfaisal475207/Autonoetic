"""The daily briefing (MVP3 M3-18; REQ-4.19-01). A demonstration workflow (BR-11).

* ``config``: the briefing's limits (``config/briefing/briefing-v1.yaml``, proposed values).
* ``compose``: the sections from the user's records, every item cited. Pure.
* ``gather``: what is read for it, inside the user's transaction.
* ``service``: building, storing and delivering it (the ``daily_briefing`` job, on demand) and
  forgetting a deleted source item.
"""
