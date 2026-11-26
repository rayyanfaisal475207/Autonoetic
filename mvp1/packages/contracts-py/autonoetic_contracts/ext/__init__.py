"""Browser-extension contract ``ext-contract 1.0.0`` (extension plan module M01).

Everything the Chrome extension and the ``/ext/v1`` API exchange. The extension decides privacy
locally; these models make sure that whatever reaches the backend can only carry fields its
privacy level allows:

* A **private** page never produces an event, so ``private`` is not a valid wire privacy level.
* No model outside ``auth`` has a password, cookie, credential, form or token field.
* Readable text exists only on ``ContentEvent``, which requires ``privacy_level = full``.

The extension contract is versioned separately from the package, with three-part semver
(``EXT_CONTRACT_VERSION``). The backend serves the current and the previous minor version
(see ``compat``).
"""

EXT_CONTRACT_VERSION = "1.0.0"
