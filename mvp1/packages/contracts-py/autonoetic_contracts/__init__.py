"""Shared Autonoetic contracts: Pydantic models that every service, tool and test agrees on.

Generated JSON Schemas live in ``mvp1/packages/contracts-ts/schemas`` and must match these
models; CI fails on drift. See this package's README for the versioning rules.
"""

CONTRACTS_VERSION = "1.11.0"
