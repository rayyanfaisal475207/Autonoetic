"""Provider request URLs (a Google calendar ID is often an email address) never reach the logs."""

import logging
from collections.abc import Iterator

import httpx
import pytest

from autonoetic.api.app import create_app
from autonoetic.config import Settings
from autonoetic.logging_policy import QUIET_LOGGERS, quiet_http_client_logs

ADDRESS = "someone%40example.edu"


@pytest.fixture(autouse=True)
def _restore_levels() -> Iterator[None]:
    before = {name: logging.getLogger(name).level for name in QUIET_LOGGERS}
    yield
    for name, level in before.items():
        logging.getLogger(name).setLevel(level)


def _request_with_address() -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    with httpx.Client(transport=transport) as client:
        client.get(f"https://www.googleapis.com/calendar/v3/calendars/{ADDRESS}/events")


def test_without_the_policy_httpx_logs_the_url(caplog: pytest.LogCaptureFixture) -> None:
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.NOTSET)
    with caplog.at_level(logging.DEBUG):
        _request_with_address()
    assert any(ADDRESS in r.getMessage() for r in caplog.records)  # the risk is real


def test_the_policy_keeps_request_urls_out_of_info_logs(caplog: pytest.LogCaptureFixture) -> None:
    quiet_http_client_logs()
    with caplog.at_level(logging.INFO):
        _request_with_address()
    assert not any(ADDRESS in r.getMessage() for r in caplog.records)


def test_the_api_applies_the_policy() -> None:
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.NOTSET)
    create_app(settings=Settings(environment="test"))
    assert all(logging.getLogger(n).level == logging.WARNING for n in QUIET_LOGGERS)
