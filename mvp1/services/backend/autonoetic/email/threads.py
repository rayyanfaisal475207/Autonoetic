"""Thread reconstruction from headers (MVP2 5).

Gmail returns a ``threadId``, but uploaded ``.eml`` files have only headers, and the two paths
must agree. Messages are grouped by their ``Message-ID``, ``In-Reply-To`` and ``References``:
any shared id puts two messages in one thread, even when an intermediate message is missing.
Subjects are never used: "Re: Meeting" joins unrelated threads.
"""

from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from autonoetic.email.model import NormalizedEmail

_EARLIEST = datetime.min.replace(tzinfo=UTC)


def _ids(message: NormalizedEmail) -> list[str]:
    ids = [*message.references]
    if message.in_reply_to:
        ids.append(message.in_reply_to)
    if message.message_id:
        ids.append(message.message_id)
    return ids


def group_threads(messages: Iterable[NormalizedEmail]) -> list[list[NormalizedEmail]]:
    """Threads in order of their first message; each thread sorted by sending time.

    A message with no ids at all is a thread of its own."""
    parent: dict[str, str] = {}

    def find(item: str) -> str:
        parent.setdefault(item, item)
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    listed: Sequence[NormalizedEmail] = list(messages)
    for message in listed:
        ids = _ids(message)
        for other in ids[1:]:
            parent[find(other)] = find(ids[0])
    groups: dict[str, list[NormalizedEmail]] = {}
    for index, message in enumerate(listed):
        ids = _ids(message)
        key = find(ids[0]) if ids else f"#{index}"
        groups.setdefault(key, []).append(message)
    threads = [
        sorted(group, key=lambda m: (m.sent_at or _EARLIEST, m.message_id or ""))
        for group in groups.values()
    ]
    return sorted(threads, key=lambda t: (t[0].sent_at or _EARLIEST, t[0].message_id or ""))
