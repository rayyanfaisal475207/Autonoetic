"""MVP2 5 Gmail connector pieces that need no database: classification, labels, the
label restriction, minimization, history and the resync budget."""

import base64
import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs
from uuid import UUID

import httpx
import pytest

from autonoetic.api.rate_limits import MemoryRateLimitStore
from autonoetic.connectors.gmail.connector import (
    GmailConnector,
    GmailLabelInfo,
    classify_gmail,
    kept_message,
    labels_of,
)
from autonoetic.connectors.gmail.policy import GmailPolicy
from autonoetic.connectors.gmail.quota import GmailQuota
from autonoetic.connectors.sdk.errors import (
    CursorInvalidError,
    MalformedResponseError,
    RetriesExhaustedError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.http import ProviderHttp
from autonoetic.connectors.sdk.retry import MAX_RETRY_AFTER_S
from autonoetic.connectors.sdk.types import Cursor, SourceRef, SyncBudget
from autonoetic.email import from_gmail

USER = UUID("01890000-0000-7000-8000-000000000001")
SOURCE = SourceRef(USER, USER, str(USER))
BASE = "https://gmail.test/gmail/v1/users/me"


def _error(status: int, reason: str) -> httpx.Response:
    return httpx.Response(
        status,
        json={"error": {"code": status, "errors": [{"reason": reason}]}},
        request=httpx.Request("GET", "https://gmail.test"),
    )


class _Tokens:
    def access_token(self) -> str:
        return "token"

    def refresh(self) -> str:
        return "token"


def _http(handler: Any) -> ProviderHttp:
    return ProviderHttp(
        httpx.Client(transport=httpx.MockTransport(handler)),
        _Tokens(),
        now=lambda: datetime(2026, 1, 5, tzinfo=UTC),
        sleep=lambda _s: None,
        classify=classify_gmail,
        rand=lambda: 0.0,
    )


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _message(message_id: str, labels: list[str]) -> dict[str, Any]:
    return {
        "id": message_id,
        "threadId": message_id,
        "labelIds": labels,
        "historyId": "7",
        "internalDate": "1767600000000",
        "snippet": "a snippet",
        "sizeEstimate": 99,
        "payload": {
            "mimeType": "text/plain",
            "headers": [
                {"name": "From", "value": "Dr. Sana Javed <sana.javed@example.edu>"},
                {"name": "To", "value": "student@example.edu"},
                {"name": "Bcc", "value": "hidden@example.edu"},
                {"name": "Received", "value": "from mx.example.edu"},
                {"name": "DKIM-Signature", "value": "v=1; a=rsa"},
                {"name": "Subject", "value": "Review"},
                {"name": "Message-ID", "value": "<r@example.edu>"},
            ],
            "body": {"size": 20, "data": _b64("The review is on Friday.")},
        },
    }


class _Mailbox:
    """A tiny Gmail: two labels, messages by label, history, and a request log."""

    def __init__(self) -> None:
        self.messages = {
            "m1": _message("m1", ["Label_1"]),
            "m2": _message("m2", ["Label_2"]),
            "m3": _message("m3", ["Label_1", "Label_3"]),
        }
        self.history: list[dict[str, Any]] = []
        self.requests: list[tuple[str, dict[str, list[str]]]] = []
        self.history_status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/gmail/v1/users/me")
        params = parse_qs(request.url.query.decode())
        self.requests.append((path, params))
        if path == "/profile":
            return httpx.Response(200, json={"historyId": "10"})
        if path == "/messages":
            label = params["labelIds"][0]
            listed = [m for m in self.messages.values() if label in m["labelIds"]]
            return httpx.Response(
                200, json={"messages": [{"id": m["id"], "threadId": m["id"]} for m in listed]}
            )
        if path.startswith("/messages/"):
            found = self.messages.get(path.split("/")[2])
            if found is None:
                return _error(404, "notFound")
            return httpx.Response(200, json=found)
        if path == "/history":
            if self.history_status != 200:
                return _error(self.history_status, "notFound")
            label = params["labelId"][0]
            records = [r for r in self.history if label in r["_labels"]]
            return httpx.Response(
                200,
                json={
                    "historyId": "20",
                    "history": [{k: v for k, v in r.items() if k != "_labels"} for r in records],
                },
            )
        return _error(404, "notFound")


# --- classification and labels ------------------------------------------------------------


@pytest.mark.parametrize("reason", ["rateLimitExceeded", "userRateLimitExceeded"])
def test_rate_limit_reasons_on_403_are_retryable(reason: str) -> None:
    response = _error(403, reason)
    assert isinstance(classify_gmail(response, response.json()), RetryableProviderError)


def test_the_daily_limit_is_not_retried_within_the_run() -> None:
    response = _error(403, "dailyLimitExceeded")
    error = classify_gmail(response, response.json())
    assert isinstance(error, RetryableProviderError)
    assert error.retry_after_s is not None and error.retry_after_s > MAX_RETRY_AFTER_S
    other = _error(403, "insufficientPermissions")
    assert classify_gmail(other, other.json()) is None  # default mapping: permission


def test_labels_are_parsed_and_only_some_are_selectable() -> None:
    labels = labels_of(
        {
            "labels": [
                {"id": "INBOX", "name": "INBOX", "type": "system"},
                {"id": "SPAM", "name": "SPAM", "type": "system"},
                {"id": "Label_1", "name": " Autonoetic ", "type": "user"},
                {"id": "bad id!", "name": "x", "type": "user"},
                {"id": "Label_2", "name": "", "type": "user"},
                "junk",
            ]
        }
    )
    assert [(lb.label_id, lb.name) for lb in labels] == [
        ("INBOX", "INBOX"),
        ("SPAM", "SPAM"),
        ("Label_1", "Autonoetic"),
    ]
    assert [lb.selectable for lb in labels] == [True, False, True]
    assert GmailLabelInfo("Label_1", "AUTONOETIC", "user").recommended
    assert not GmailLabelInfo("Label_9", "Autonoetic", "system").recommended
    with pytest.raises(MalformedResponseError):
        labels_of({"labels": "nope"})


# --- minimization -----------------------------------------------------------------------------


def test_what_is_kept_of_a_message() -> None:
    kept = kept_message(_message("m1", ["Label_1"]))
    assert set(kept) == {"id", "threadId", "internalDate", "payload"}
    names = [h["name"] for h in kept["payload"]["headers"]]
    assert names == ["From", "To", "Subject", "Message-ID"]  # no Bcc, Received or DKIM
    email = from_gmail(kept)
    assert email.subject == "Review" and email.body == "The review is on Friday."
    assert "hidden@example.edu" not in json.dumps(kept)


def test_attachment_and_image_bytes_are_never_kept() -> None:
    raw = _message("m1", ["Label_1"])
    raw["payload"] = {
        "mimeType": "multipart/mixed",
        "headers": [],
        "parts": [
            {"partId": "0", "mimeType": "text/plain", "body": {"size": 2, "data": _b64("hi")}},
            {"partId": "1", "mimeType": "image/png", "body": {"size": 3, "data": "AAAA"}},
            {
                "partId": "2",
                "mimeType": "application/pdf",
                "filename": "a.pdf",
                "body": {"size": 3, "attachmentId": "att", "data": "AAAA"},
            },
        ],
    }
    parts = kept_message(raw)["payload"]["parts"]
    assert parts[0]["body"] == {"size": 2, "data": _b64("hi")}
    assert parts[1]["body"] == {"size": 3}
    assert parts[2]["body"] == {"size": 3, "attachmentId": "att"}


# --- the label restriction ----------------------------------------------------------------------


def test_initial_sync_lists_each_selected_label_and_reads_only_what_they_returned() -> None:
    mailbox = _Mailbox()
    connector = GmailConnector(_http(mailbox), labels=("Label_1",))
    result = connector.initial_sync(SOURCE, SyncBudget())
    assert sorted(i.provider_item_id for i in result.items) == ["m1", "m3"]
    assert result.next_cursor == Cursor("gmail_history_id", "10")
    reads = [p for p, _ in mailbox.requests if p.startswith("/messages/")]
    assert sorted(reads) == ["/messages/m1", "/messages/m3"]  # never m2
    listings = [q for p, q in mailbox.requests if p == "/messages"]
    assert [q["labelIds"] for q in listings] == [["Label_1"]]  # one label per call
    assert listings[0]["q"] == ["newer_than:90d"] and listings[0]["includeSpamTrash"] == ["false"]
    assert set(connector.messages) == {"m1", "m3"}


def test_two_selected_labels_are_listed_separately_and_read_once() -> None:
    mailbox = _Mailbox()
    connector = GmailConnector(_http(mailbox), labels=("Label_1", "Label_3"))
    result = connector.initial_sync(SOURCE, SyncBudget())
    assert sorted(i.provider_item_id for i in result.items) == ["m1", "m3"]
    reads = [p for p, _ in mailbox.requests if p.startswith("/messages/")]
    assert reads.count("/messages/m3") == 1


def test_a_message_relabelled_between_list_and_read_is_dropped() -> None:
    mailbox = _Mailbox()
    original = mailbox.__call__

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/messages/m3"):
            return httpx.Response(200, json=_message("m3", ["Label_2"]))  # no selected label now
        return original(request)

    connector = GmailConnector(_http(handler), labels=("Label_1",))
    result = connector.initial_sync(SOURCE, SyncBudget())
    assert [i.provider_item_id for i in result.items] == ["m1"]
    assert "m3" not in connector.messages


def test_the_cap_limits_how_many_messages_are_read() -> None:
    mailbox = _Mailbox()
    connector = GmailConnector(
        _http(mailbox), labels=("Label_1",), policy=GmailPolicy(message_cap=1)
    )
    result = connector.initial_sync(SOURCE, SyncBudget())
    assert len(result.items) == 1 and connector.capped


def test_stored_messages_are_not_read_again_only_relisted() -> None:
    mailbox = _Mailbox()
    connector = GmailConnector(_http(mailbox), labels=("Label_1",), known=frozenset({"m1", "m9"}))
    result = connector.initial_sync(SOURCE, SyncBudget())
    reads = [p for p, _ in mailbox.requests if p.startswith("/messages/")]
    assert reads == ["/messages/m3"]
    by_id = {i.provider_item_id: i.structured for i in result.items}
    assert by_id["m1"] == {"selectedLabelIds": ["Label_1"], "content": False}
    assert by_id["m9"] == {"selectedLabelIds": [], "content": False}  # no selected label left
    unwindowed = [q for p, q in mailbox.requests if p == "/messages" and "q" not in q]
    assert len(unwindowed) == 1


# --- history ------------------------------------------------------------------------------------


def _record(record_id: int, key: str, message_id: str, labels: list[str]) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "message": {"id": message_id, "threadId": message_id, "labelIds": labels}
    }
    return {"id": str(record_id), key: [entry], "_labels": labels or ["Label_1"]}


def test_history_adds_reads_new_messages_and_relabels_known_ones_without_reading() -> None:
    mailbox = _Mailbox()
    mailbox.messages["m4"] = _message("m4", ["Label_1"])
    mailbox.history = [
        _record(11, "messagesAdded", "m4", ["Label_1"]),
        _record(12, "labelsRemoved", "m1", ["INBOX"]),
        _record(13, "messagesAdded", "m5", ["Label_2"]),  # another label: never read
    ]
    mailbox.history[1]["_labels"] = ["Label_1"]  # reported under the removed label
    connector = GmailConnector(_http(mailbox), labels=("Label_1",), known=frozenset({"m1"}))
    result = connector.incremental_sync(SOURCE, Cursor("gmail_history_id", "10"), SyncBudget())
    assert result.next_cursor == Cursor("gmail_history_id", "20")
    by_id = {i.provider_item_id: i for i in result.items}
    assert set(by_id) == {"m1", "m4"}
    assert by_id["m1"].structured == {
        "selectedLabelIds": [],
        "content": False,
        "labelIds": ["INBOX"],
    }
    reads = [p for p, _ in mailbox.requests if p.startswith("/messages/")]
    assert reads == ["/messages/m4"]
    history = [q for p, q in mailbox.requests if p == "/history"]
    assert history[0]["startHistoryId"] == ["10"] and history[0]["labelId"] == ["Label_1"]
    assert sorted(history[0]["historyTypes"]) == sorted(
        ["messageAdded", "messageDeleted", "labelAdded", "labelRemoved"]
    )


def test_a_deleted_known_message_is_a_provider_deletion() -> None:
    mailbox = _Mailbox()
    mailbox.history = [_record(11, "messagesDeleted", "m1", [])]
    connector = GmailConnector(_http(mailbox), labels=("Label_1",), known=frozenset({"m1"}))
    result = connector.incremental_sync(SOURCE, Cursor("gmail_history_id", "10"), SyncBudget())
    assert [(i.provider_item_id, i.deleted) for i in result.items] == [("m1", True)]


def test_a_message_moved_to_the_trash_or_spam_is_excluded_and_back_when_restored() -> None:
    # Gmail's Delete is the trash: the message keeps its labels for 30 days (staging proof).
    mailbox = _Mailbox()
    mailbox.messages["m6"] = _message("m6", ["Label_1", "SPAM"])
    mailbox.history = [
        _record(11, "labelsAdded", "m1", ["Label_1", "INBOX", "TRASH"]),
        _record(12, "labelsRemoved", "m3", ["Label_1", "INBOX"]),  # taken out of the trash
        _record(13, "messagesAdded", "m6", ["Label_1", "SPAM"]),  # arrives as spam
    ]
    connector = GmailConnector(_http(mailbox), labels=("Label_1",), known=frozenset({"m1", "m3"}))
    result = connector.incremental_sync(SOURCE, Cursor("gmail_history_id", "10"), SyncBudget())
    by_id = {i.provider_item_id: i.structured for i in result.items}
    assert set(by_id) == {"m1", "m3"}
    assert by_id["m1"]["selectedLabelIds"] == []  # excluded, like a removed label
    assert not any(i.deleted for i in result.items)  # kept for the grace period
    assert by_id["m3"]["selectedLabelIds"] == ["Label_1"]
    reads = [p for p, _ in mailbox.requests if p.startswith("/messages/")]
    assert reads == []  # neither the trashed nor the spam message is read


def test_a_refused_history_cursor_asks_for_a_full_resync() -> None:
    mailbox = _Mailbox()
    mailbox.history_status = 404
    connector = GmailConnector(_http(mailbox), labels=("Label_1",))
    with pytest.raises(CursorInvalidError):
        connector.incremental_sync(SOURCE, Cursor("gmail_history_id", "1"), SyncBudget())


def test_a_full_resync_beyond_the_budget_waits() -> None:
    mailbox = _Mailbox()
    connector = GmailConnector(_http(mailbox), labels=("Label_1",), resync_allowed=False)
    with pytest.raises(RetriesExhaustedError) as caught:
        connector.initial_sync(SOURCE, SyncBudget())
    assert caught.value.code == "resync_budget"
    assert mailbox.requests == []  # nothing listed


def test_every_call_spends_its_quota_units() -> None:
    mailbox = _Mailbox()
    spent: list[int] = []
    connector = GmailConnector(_http(mailbox), labels=("Label_1",), spend=spent.append)
    connector.initial_sync(SOURCE, SyncBudget())
    assert spent == [1, 5, 60, 60]  # profile, one list page, two full reads


# --- quota --------------------------------------------------------------------------------------


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def test_the_bucket_waits_for_units_and_gives_up_beyond_the_limit() -> None:
    clock = _Clock()
    quota = GmailQuota(MemoryRateLimitStore(), "gmail-quota:a", 60, lambda: clock.now, clock.sleep)
    quota.spend(60)  # a full minute's worth at once
    quota.spend(30)  # waits 30 s for 30 units
    assert clock.slept == [30.0]
    tiny = GmailQuota(MemoryRateLimitStore(), "gmail-quota:b", 10, lambda: clock.now, clock.sleep)
    with pytest.raises(RetriesExhaustedError) as caught:
        tiny.spend(60)  # can never fit in a 10-unit bucket within the wait limit
    assert caught.value.code == "quota_wait"


@pytest.mark.parametrize(
    ("response", "drains"),
    [
        (_error(429, "rateLimitExceeded"), True),
        (_error(403, "userRateLimitExceeded"), True),
        (_error(403, "insufficientPermissions"), False),
        (httpx.Response(200, json={}), False),
    ],
)
def test_googles_rate_limit_answers_drain_the_bucket(
    response: httpx.Response, drains: bool
) -> None:
    store = MemoryRateLimitStore()
    clock = _Clock()
    quota = GmailQuota(store, "gmail-quota:a", 60, lambda: clock.now, clock.sleep)
    quota.observe(response, response.json())
    assert store.take("gmail-quota:a", 60, 60.0, clock.now, cost=1).allowed is not drains
