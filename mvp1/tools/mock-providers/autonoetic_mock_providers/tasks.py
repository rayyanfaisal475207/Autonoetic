"""Mock Google Tasks API v1: the subset the Tasks connector reads (MVP3 M3-02).

Endpoints, under ``/tasks/v1``:

* ``GET /users/@me/lists``: the account's task lists (``maxResults`` up to 1000, page tokens).
* ``GET /lists/{tasklist}/tasks``: one list's tasks, with Google's filters: ``showCompleted``
  (default true), ``showHidden`` (default false), ``showDeleted`` (default false) and
  ``updatedMin`` (an RFC 3339 lower bound on ``updated``, inclusive). ``maxResults`` is at most
  100 (default 20). A list the account doesn't have, or one deleted, answers 404 ``notFound``.

**Scopes.** ``tasks.readonly`` or ``tasks`` is needed; any other token gets 403
``insufficientPermissions``, so a connector that forgets incremental consent fails here as it
would at Google. Writes are not served: the product only reads.

**Hidden tasks.** Google's own apps mark a completed task ``hidden`` when the user clears it,
so a reader that leaves ``showHidden`` off never sees those completions. The mock keeps the
flag as the fixture or a change gives it.

**Changes.** :meth:`TasksState.apply_change` takes a row of a world's ``tasks/changes.jsonl``
(``container``, ``item_id`` and the task's whole JSON after the change in ``resource``) or an
explicit step ``{"op": ...}``: ``put`` (``list_id``, ``task``: the whole task), ``patch``
(``list_id``, ``task_id``, ``fields``), ``delete`` (``deleted: true``, as Google reports a
deletion), ``purge`` (the task is gone without a trace, as after Google stops returning
deleted tasks), ``delete_list`` and ``invalidate_cursors``. A step without its own ``updated``
is stamped with the mock's clock, always later than the task's previous ``updated``.

**Refused cursors.** Google Tasks has no sync token: a reader keeps the highest ``updated`` it
has seen and asks again with ``updatedMin``. ``invalidate_cursors`` (``POST
/_admin/tasks/invalidate-cursors``) makes any ``updatedMin`` before the moment of the call
answer ``cursor_status`` (400 ``invalid`` by default, or 410), so the connector's full resync
can be tested. Google documents no such answer; the staging proof records what it really does.
"""

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

TASKS_SCOPES = frozenset(
    {"https://www.googleapis.com/auth/tasks.readonly", "https://www.googleapis.com/auth/tasks"}
)
MAX_TASKS_PAGE = 100  # Google: tasks.list maxResults is at most 100
MAX_LISTS_PAGE = 1000
CURSOR_STATUSES = (400, 410)


def rfc3339(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse_time(value: str) -> datetime:
    moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _etag(task: dict[str, Any]) -> str:
    body = {k: v for k, v in task.items() if k != "etag"}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return f'"{digest[:16]}"'


@dataclass
class TasksState:
    lists: list[dict[str, Any]] = field(default_factory=list)
    tasks: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)  # list -> id -> task
    deleted_lists: set[str] = field(default_factory=set)
    cursor_floor: datetime | None = None  # ``updatedMin`` before this is refused
    cursor_status: int = 400
    now: Callable[[], datetime] = field(default=lambda: datetime(2026, 1, 1, tzinfo=UTC))
    _fixture: tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]] | None = None

    # --- fixtures -----------------------------------------------------------------------

    @classmethod
    def from_world(cls, world_dir: Path) -> "TasksState":
        """Load ``tasks/tasklists.json`` and ``tasks/tasks/<list id>.json``. A world without a
        ``tasks`` folder has no task lists."""
        tasks_dir = world_dir / "tasks"
        state = cls()
        if tasks_dir.is_dir():
            listing = json.loads((tasks_dir / "tasklists.json").read_text(encoding="utf-8"))
            items: dict[str, list[dict[str, Any]]] = {}
            for path in sorted((tasks_dir / "tasks").glob("*.json")):
                items[path.stem] = json.loads(path.read_text(encoding="utf-8")).get("items", [])
            state._fixture = (listing.get("items", []), items)
        state.reset()
        return state

    def reset(self) -> None:
        lists, items = self._fixture or ([], {})
        self.lists = copy.deepcopy(lists)
        self.tasks = {entry["id"]: {} for entry in self.lists}
        for list_id, tasks in items.items():
            bucket = self.tasks.setdefault(list_id, {})
            for task in tasks:
                task = copy.deepcopy(task)
                task.setdefault("etag", _etag(task))
                bucket[task["id"]] = task
        self.deleted_lists = set()
        self.cursor_floor = None
        self.cursor_status = 400

    # --- changes ------------------------------------------------------------------------

    def _stamp(self, previous: dict[str, Any] | None, task: dict[str, Any]) -> None:
        """``updated`` from the mock's clock, strictly after the task's previous one."""
        moment = self.now()
        if previous is not None and isinstance(previous.get("updated"), str):
            earlier = parse_time(previous["updated"])
            if moment <= earlier:
                moment = earlier + timedelta(milliseconds=1)
        task["updated"] = rfc3339(moment)

    def _put(self, list_id: str, task: dict[str, Any], *, stamp: bool) -> None:
        bucket = self.tasks.setdefault(list_id, {})
        previous = bucket.get(task["id"])
        task = copy.deepcopy(task)
        task.pop("etag", None)
        if stamp or "updated" not in task:
            self._stamp(previous, task)
        task["etag"] = _etag(task)
        bucket[task["id"]] = task

    def apply_change(self, change: dict[str, Any]) -> None:
        if "resource" in change:  # a row of the world's tasks/changes.jsonl
            self._put(change["container"], change["resource"], stamp=False)
            return
        op = change["op"]
        if op == "put":
            self._put(change["list_id"], change["task"], stamp="updated" not in change["task"])
        elif op in ("patch", "delete"):
            current = self.tasks[change["list_id"]][change["task_id"]]
            fields = {"deleted": True} if op == "delete" else dict(change["fields"])
            merged = {**current, **fields}
            for name, value in fields.items():
                if value is None:
                    merged.pop(name, None)  # a field set to null is removed, as Google does
            self._put(change["list_id"], merged, stamp=True)
        elif op == "purge":
            self.tasks[change["list_id"]].pop(change["task_id"], None)
        elif op == "delete_list":
            self.deleted_lists.add(change["list_id"])
        elif op == "invalidate_cursors":
            self.invalidate_cursors()
        else:
            raise ValueError(f"unknown Tasks change {op!r}")

    def invalidate_cursors(self) -> None:
        self.cursor_floor = self.now()

    def set_cursor_status(self, status: int) -> None:
        if status not in CURSOR_STATUSES:
            raise ValueError(f"cursor_status must be one of {CURSOR_STATUSES}")
        self.cursor_status = status

    def visible_lists(self) -> list[dict[str, Any]]:
        return [entry for entry in self.lists if entry["id"] not in self.deleted_lists]


def _flag(value: str | None, default: bool) -> bool:
    return default if value is None else value.lower() == "true"


def add_tasks_routes(
    app: FastAPI,
    tasks: Callable[[], TasksState],
    granted_scopes: Callable[[Request], str | None],
    take_fault: Callable[[str, str, frozenset[str]], Any],
    google_error: Callable[..., JSONResponse],
) -> None:
    def access(request: Request) -> JSONResponse | None:
        scopes = granted_scopes(request)
        if scopes is None:
            return google_error(401, "authError", "Invalid Credentials")
        if not set(scopes.split()) & TASKS_SCOPES:
            return google_error(
                403, "insufficientPermissions", "Request had insufficient authentication scopes."
            )
        return None

    def page_size(value: str | None, default: int, maximum: int) -> int | JSONResponse:
        if value is None:
            return default
        try:
            size = int(value)
        except ValueError:
            return google_error(400, "invalid", "Invalid value for maxResults")
        if size < 1:
            return google_error(400, "invalid", "Invalid value for maxResults")
        return min(size, maximum)

    @app.get("/tasks/v1/users/@me/lists")
    def tasklists_list(request: Request) -> Response:
        refused = access(request)
        if refused is not None:
            return refused
        q = request.query_params
        size = page_size(q.get("maxResults"), 20, MAX_LISTS_PAGE)
        if isinstance(size, JSONResponse):
            return size
        visible = tasks().visible_lists()
        offset = int(q.get("pageToken") or 0)
        body: dict[str, Any] = {
            "kind": "tasks#taskLists",
            "etag": f'"lists-{len(visible)}"',
            "items": visible[offset : offset + size],
        }
        if offset + size < len(visible):
            body["nextPageToken"] = str(offset + size)
        return JSONResponse(body)

    @app.get("/tasks/v1/lists/{tasklist}/tasks")
    def tasks_list(request: Request, tasklist: str) -> Response:
        refused = access(request)
        if refused is not None:
            return refused
        state = tasks()
        if tasklist in state.deleted_lists or tasklist not in {e["id"] for e in state.lists}:
            return google_error(404, "notFound", "Task list not found.")
        q = request.query_params
        size = page_size(q.get("maxResults"), 20, MAX_TASKS_PAGE)
        if isinstance(size, JSONResponse):
            return size
        since: datetime | None = None
        if q.get("updatedMin"):
            try:
                since = parse_time(q["updatedMin"])
            except ValueError:
                return google_error(400, "invalid", "Invalid value for updatedMin")
            if state.cursor_floor is not None and since < state.cursor_floor:
                if state.cursor_status == 410:
                    return google_error(
                        410, "deleted", "updatedMin is too old; read the list again"
                    )
                return google_error(400, "invalid", "Invalid value for updatedMin")
        show_completed = _flag(q.get("showCompleted"), True)
        show_hidden = _flag(q.get("showHidden"), False)
        show_deleted = _flag(q.get("showDeleted"), False)

        def shown(task: dict[str, Any]) -> bool:
            if task.get("deleted") and not show_deleted:
                return False
            if task.get("hidden") and not show_hidden:
                return False
            if task.get("status") == "completed" and not show_completed:
                return False
            return since is None or parse_time(task["updated"]) >= since

        listed = sorted(
            (t for t in state.tasks.get(tasklist, {}).values() if shown(t)),
            key=lambda t: (str(t.get("position", "")), t["id"]),
        )
        offset = int(q.get("pageToken") or 0)
        items = listed[offset : offset + size]
        if items and take_fault("GET", request.url.path, frozenset({"duplicate"})):
            items = [items[0], *items]
        if take_fault("GET", request.url.path, frozenset({"malformed_item"})):
            items = [{"kind": "tasks#task", "title": "no id", "status": "needsAction"}, *items]
        body: dict[str, Any] = {"kind": "tasks#tasks", "etag": f'"{tasklist}-{offset}"'}
        body["items"] = items
        if offset + size < len(listed):
            body["nextPageToken"] = str(offset + size)
        return JSONResponse(body)
