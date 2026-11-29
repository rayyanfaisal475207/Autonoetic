"""Logging rules shared by the API and the worker processes.

HTTP client libraries log every request URL at INFO. Provider URLs carry personal data (a Google
calendar's ID is often the account's email address) and sync cursors, so those loggers are held
at WARNING everywhere. Our own modules log events without request URLs.
"""

import logging

QUIET_LOGGERS = ("httpx", "httpcore")


def quiet_http_client_logs() -> None:
    """Keep request-URL logging (INFO and DEBUG) of the HTTP client libraries out of the logs."""
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
