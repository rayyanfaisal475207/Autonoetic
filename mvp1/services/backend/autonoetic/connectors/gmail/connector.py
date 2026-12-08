"""Read-only Gmail connector restricted to the labels the user selects (MVP2 5).

Scope: ``gmail.readonly`` (restricted; docs/connectors/gmail-checklist.md), added to the
existing Google connection by incremental consent. Google offers no per-label scope, so the
label restriction is this connector's job: every list call names one selected label, and a
message is read only if such a call returned it.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from autonoetic.connectors.sdk.errors import (
    MalformedResponseError,
    ProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.retry import MAX_RETRY_AFTER_S

GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
CURSOR_TYPE = "gmail_history_id"
LABEL_ID_PATTERN = r"^[A-Za-z0-9_-]{1,128}$"
RATE_LIMIT_REASONS = frozenset({"rateLimitExceeded", "userRateLimitExceeded"})
# System labels a user may select. Spam, trash, drafts and the unread marker never are.
SELECTABLE_SYSTEM_LABELS = frozenset({"INBOX", "SENT", "STARRED", "IMPORTANT"})
RECOMMENDED_LABEL = "autonoetic"  # the dedicated label the connect screen recommends


@dataclass(frozen=True)
class GmailLabelInfo:
    label_id: str
    name: str
    label_type: str  # system | user

    @property
    def selectable(self) -> bool:
        return self.label_type == "user" or self.label_id in SELECTABLE_SYSTEM_LABELS

    @property
    def recommended(self) -> bool:
        return self.label_type == "user" and self.name.strip().lower() == RECOMMENDED_LABEL


@dataclass(frozen=True)
class GmailConfig:
    api_base: str = "https://gmail.googleapis.com/gmail/v1"


def classify_gmail(response: httpx.Response, body: Any) -> ProviderError | None:
    """Gmail specifics (checklist, "Retry policy"): 403 rate-limit reasons are retried; the
    project's daily cap is not retried in this run (the source waits for its next poll)."""
    if response.status_code != 403 or not isinstance(body, dict):
        return None
    errors = (body.get("error") or {}).get("errors") or []
    reasons = {e.get("reason") for e in errors if isinstance(e, dict)}
    if reasons & RATE_LIMIT_REASONS:
        return RetryableProviderError("rate_limited")
    if "dailyLimitExceeded" in reasons:
        return RetryableProviderError("daily_limit", retry_after_s=MAX_RETRY_AFTER_S + 1)
    return None


def labels_of(body: Any) -> list[GmailLabelInfo]:
    """``labels.list`` → labels with a valid ID and name; anything else is skipped."""
    if not isinstance(body, Mapping) or not isinstance(body.get("labels", []), list):
        raise MalformedResponseError("malformed_body", "labels is not a list")
    out: list[GmailLabelInfo] = []
    for raw in body.get("labels", []):
        if not isinstance(raw, Mapping):
            continue
        label_id, name = raw.get("id"), raw.get("name")
        kind = "system" if raw.get("type") == "system" else "user"
        valid = isinstance(label_id, str) and re.fullmatch(LABEL_ID_PATTERN, label_id)
        if valid and isinstance(name, str) and name.strip():
            out.append(GmailLabelInfo(str(label_id), name.strip()[:255], kind))
    return out


class GmailConnector:
    """Gmail API calls for one mailbox (``users/me``)."""

    cursor_type = CURSOR_TYPE

    def __init__(self, http: ProviderHttp, config: GmailConfig | None = None) -> None:
        self._http = http
        self._config = config or GmailConfig()

    def _url(self, *parts: str) -> str:
        return "/".join([self._config.api_base, "users", "me", *parts])

    def list_labels(self) -> list[GmailLabelInfo]:
        return labels_of(self._http.get_json(self._url("labels")))
