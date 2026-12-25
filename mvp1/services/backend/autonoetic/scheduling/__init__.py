"""Durable per-user scheduled jobs (MVP3 M3-01; SRS Table 6 ``proactivity``, REQ-4.16-04, OTH-08).

* :mod:`.config`: the job kinds and their default schedules (``config/scheduling``).
* :mod:`.recurrence`: the next local time in the user's IANA zone, across DST changes.
* :mod:`.jobs`: job and run rows, the ``SKIP LOCKED`` claims, the run-once execution and the
  deletion residue queries.
* :mod:`.scheduler`: the scheduler process's round (provision, claim, send, heartbeat).
* :mod:`.registry` and :mod:`.handlers`: the hook later modules register their handlers on.
* :mod:`.status`: the scheduler's health for ``/readyz`` and the container health check.
"""
