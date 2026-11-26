"""Mock of the Autonoetic ``/ext/v1`` API (extension plan module M03).

Deterministic, in-memory and single-process. It imports the shared ``autonoetic_contracts.ext``
models, so it accepts and rejects exactly what the contract says. Test-only routes under
``/_`` let tests inspect every request, set backend state, queue commands and inject faults.

Never deploy it: it auto-approves sign-in and keeps everything in memory.
"""

from mock_ext_backend.app import create_app

__all__ = ["create_app"]
