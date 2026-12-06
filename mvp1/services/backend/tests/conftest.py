"""Test-wide setup.

Every ``TestClient`` echoes the CSRF cookie in the ``X-CSRF-Token`` header, as the web client
does, so the CSRF check stays on in every test. Tests of the refusal send ``X-Test-No-CSRF``.
"""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from autonoetic.api.csrf import attach_csrf_header

_original_init = TestClient.__init__


def _init_with_csrf(self: TestClient, *args: Any, **kwargs: Any) -> None:
    _original_init(self, *args, **kwargs)
    attach_csrf_header(self)


@pytest.fixture(autouse=True, scope="session")
def _csrf_echo_for_test_clients() -> Any:
    TestClient.__init__ = _init_with_csrf  # type: ignore[method-assign]
    yield
    TestClient.__init__ = _original_init  # type: ignore[method-assign]
