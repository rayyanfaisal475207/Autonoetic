"""Google Tasks, Google Contacts and GitHub fixtures of a world, as revisions over time (M3-19).

Every item (a task, a contact, an issue, a pull request, a commit, a release) is a list of
:class:`Revision` objects: the provider's own JSON resource and the moment the app can first
read it. Revision 1 is the item at the connection, or as it arrives later; each later change
is a revision of its own. The folders the mock providers load hold revision 1 of everything
present at the connection, and ``changes.jsonl`` holds the later revisions in time order.

**Ledger statements.** Each value a selected item shows (a task's due day and status, a
contact's addresses and organization, an issue's or pull request's state) becomes a statement
here, with the interval in which the item shows it (``holds``). A statement is never written
down by hand, and it never holds before the item shows its value or after the item stops
showing it, which is the rule the calendar got in Gate 4 round 9.

Only what the requirements allow is rendered: a task's due is a day (REQ-4.6-02), a contact has
names, email addresses and organizations (REQ-4.6-04), a repository has issue and pull-request
titles, bodies and state, commit messages and times, and releases, with no diffs or code
(REQ-4.6-05).
"""

from collections.abc import Iterable, Iterator
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from autonoetic_contracts.worlds import Person

from autonoetic_worldgen.evidence import Seeded
from autonoetic_worldgen.mvp3_spec import ContactsSpec, GitHubSpec, Mvp3Spec, TasksSpec
from autonoetic_worldgen.spec import WorldSpecBundle

SourceKind = Literal["task", "contact", "issue", "pull", "commit", "release"]
UTC_FORMAT = "%Y-%m-%dT%H:%M:%S.000Z"
GITHUB_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
API = "https://api.github.com"
PERMISSIONS = {"contents": "read", "issues": "read", "metadata": "read", "pull_requests": "read"}


def day_text(day: date) -> str:
    return f"{day:%A} {day.day} {day:%B %Y}"


def task_due(day: date) -> str:
    """Google Tasks' ``due``: midnight UTC of the day; the time part carries no information."""
    return f"{day.isoformat()}T00:00:00.000Z"


def google_time(at: datetime) -> str:
    return at.astimezone(UTC).strftime(UTC_FORMAT)


def github_time(at: datetime) -> str:
    return at.astimezone(UTC).strftime(GITHUB_FORMAT)


@dataclass(frozen=True)
class Revision:
    source: str  # tasks:<key>, contacts:<key> or github:<repo>/<kind>/<number, sha or tag>
    kind: SourceKind
    number: int  # 1, 2, 3 … in the order the app can read them
    at: datetime  # the app can read it from here on (never before the connection)
    changed_at: datetime  # when it changed at the provider
    container: str  # the task list ID, the repository full name, or "contacts"
    item_id: str
    selected: bool
    resource: dict[str, Any]
    op: str = "present"  # present, complete, reopen, due, delete, closed, merged …
    actor: str | None = None  # the persona person who did it (GitHub)


@dataclass
class Fixtures:
    """Every source of the three providers, and the static files beside them."""

    revisions: dict[str, list[Revision]] = field(default_factory=dict)
    connect: dict[str, datetime] = field(default_factory=dict)  # tasks, contacts, github
    statics: dict[str, Any] = field(default_factory=dict)  # path -> JSON document

    def at(self, source: str, moment: datetime) -> Revision | None:
        """The revision the app can read at ``moment``; None if it can't read the item yet or
        ever (an unselected list or repository)."""
        found = [r for r in self.revisions[source] if r.at <= moment and r.selected]
        return found[-1] if found else None

    def all(self) -> Iterator[Revision]:
        for revisions in self.revisions.values():
            yield from revisions

    def moments(self) -> set[datetime]:
        return {r.at for r in self.all() if r.selected}


def _add(
    out: Fixtures,
    provider: str,
    source: str,
    kind: SourceKind,
    container: str,
    item_id: str,
    selected: bool,
    states: Iterable[tuple[datetime, dict[str, Any], str, str | None]],
) -> None:
    """Merge the states before the connection into revision 1."""
    connect = out.connect[provider]
    rows: list[Revision] = []
    for changed_at, resource, op, actor in sorted(states, key=lambda s: s[0]):
        revision = Revision(
            source=source,
            kind=kind,
            number=len(rows) + 1,
            at=max(changed_at, connect),
            changed_at=changed_at,
            container=container,
            item_id=item_id,
            selected=selected,
            resource=resource,
            op=op,
            actor=actor,
        )
        if rows and changed_at <= connect:
            rows[-1] = Revision(**{**revision.__dict__, "number": 1})
        else:
            rows.append(revision)
    out.revisions[source] = rows


# --- Google Tasks -----------------------------------------------------------------------------


def _render_tasks(out: Fixtures, spec: TasksSpec, seeded: Seeded) -> None:
    out.connect["tasks"] = spec.connect_at
    lists = {}
    for entry in spec.lists:
        list_id = seeded.token("tasklist", entry.key, length=30)
        lists[entry.key] = (list_id, entry.selected)
        created = min((t.created_at for t in spec.tasks if t.list == entry.key), default=None)
        out.statics.setdefault("tasks/tasklists.json", {"kind": "tasks#taskLists", "items": []})[
            "items"
        ].append(
            {
                "kind": "tasks#taskList",
                "id": list_id,
                "etag": f'"{seeded.hex("tasklist-etag", entry.key)}"',
                "title": entry.title,
                "updated": google_time(created or spec.connect_at),
                "selfLink": f"https://www.googleapis.com/tasks/v1/users/@me/lists/{list_id}",
            }
        )
    out.statics["tasks/selection.json"] = {
        "selected": [i for i, chosen in lists.values() if chosen],
        "connected_at": spec.connect_at.isoformat(),
    }
    for index, task in enumerate(spec.tasks):
        list_id, selected = lists[task.list]
        task_id = seeded.token("task", task.key, length=22)

        def resource(
            at: datetime, *, body: dict[str, Any], key: str = task.key, tid: str = task_id
        ) -> dict[str, Any]:
            return {**body, "etag": f'"{seeded.hex("task-etag", key, tid, at.isoformat())}"'}

        body: dict[str, Any] = {
            "kind": "tasks#task",
            "id": task_id,
            "title": task.title,
            "updated": google_time(task.created_at),
            "selfLink": f"https://www.googleapis.com/tasks/v1/lists/{list_id}/tasks/{task_id}",
            "position": f"{index:020d}",
            "status": "needsAction",
            "links": [],
            "webViewLink": f"https://tasks.google.com/task/{task_id}",
        }
        if task.notes:
            body["notes"] = task.notes
        if task.due:
            body["due"] = task_due(task.due)
        states: list[tuple[datetime, dict[str, Any], str, str | None]] = [
            (task.created_at, resource(task.created_at, body=body), "present", None)
        ]
        for change in (c for c in spec.changes if c.task == task.key):
            body = {**deepcopy(body), "updated": google_time(change.at)}
            if change.op == "complete":
                body |= {"status": "completed", "completed": google_time(change.at)}
            elif change.op == "reopen":
                body["status"] = "needsAction"
                body.pop("completed", None)
            elif change.op == "due":
                body["due"] = task_due(change.due) if change.due else None
            else:
                body["deleted"] = True
            states.append((change.at, resource(change.at, body=body), change.op, None))
        _add(out, "tasks", f"tasks:{task.key}", "task", list_id, task_id, selected, states)


# --- Google Contacts --------------------------------------------------------------------------


def _render_contacts(out: Fixtures, spec: ContactsSpec, seeded: Seeded) -> None:
    out.connect["contacts"] = spec.connect_at
    for contact in spec.contacts:
        number = int(seeded.hex("contact", contact.key, length=15), 16) % 10**18
        resource_name = f"people/c{number:018d}"
        source_id = f"{number:x}"
        emails, organization, deleted = list(contact.emails), contact.organization, False

        def person(at: datetime, key: str = contact.key, name: str = contact.name) -> Any:
            source = {"type": "CONTACT", "id": source_id}  # noqa: B023 - used in this iteration
            etag = seeded.hex("contact-etag", key, at.isoformat())
            body: dict[str, Any] = {
                "resourceName": resource_name,  # noqa: B023
                "etag": f"%{etag}",
                "metadata": {
                    "sources": [{**source, "etag": f"#{etag}", "updateTime": google_time(at)}],
                    "objectType": "PERSON",
                },
            }
            if deleted:  # noqa: B023
                body["metadata"]["deleted"] = True
                return body
            primary = {"primary": True, "source": source}
            words = name.split()
            body["names"] = [
                {
                    "metadata": primary,
                    "displayName": name,
                    "familyName": words[-1] if len(words) > 1 else "",
                    "givenName": " ".join(words[:-1]) or name,
                    "unstructuredName": name,
                }
            ]
            if emails:  # noqa: B023
                body["emailAddresses"] = [
                    {"metadata": primary if i == 0 else {"source": source}, "value": value}
                    for i, value in enumerate(emails)  # noqa: B023
                ]
            if organization:  # noqa: B023
                body["organizations"] = [{"metadata": primary, "name": organization}]  # noqa: B023
            return body

        created = spec.connect_at - timedelta(days=30)
        states: list[tuple[datetime, dict[str, Any], str, str | None]] = [
            (created, person(created), "present", None)
        ]
        for change in (c for c in spec.changes if c.contact == contact.key):
            if change.op == "add_email":
                emails.append(change.value or "")
            elif change.op == "organization":
                organization = change.value
            else:
                deleted = True
            states.append((change.at, person(change.at), change.op, None))
        _add(
            out, "contacts", f"contacts:{contact.key}", "contact", "contacts", resource_name, True,
            states,
        )  # fmt: skip


# --- GitHub -----------------------------------------------------------------------------------


def _render_github(
    out: Fixtures, spec: GitHubSpec, seeded: Seeded, people: dict[str, Person]
) -> None:
    out.connect["github"] = spec.connect_at

    def number_id(*parts: str) -> int:
        return int(seeded.hex("github", *parts, length=8), 16) % 900_000_000 + 100_000_000

    def user(person: str) -> dict[str, Any]:
        login = spec.logins[person]
        return {
            "login": login,
            "id": number_id("user", login),
            "node_id": f"U_{seeded.token('github-user', login, length=16)}",
            "type": "User",
            "html_url": f"https://github.com/{login}",
        }

    account = {
        "login": spec.account,
        "id": number_id("account", spec.account),
        "type": spec.account_type,
    }
    repositories: dict[str, dict[str, Any]] = {}
    for repo in spec.repositories:
        full = f"{spec.account}/{repo.name}"
        pushed = [c.at for c in spec.commits if c.repo == repo.key and c.at <= spec.connect_at]
        repositories[repo.key] = {
            "id": number_id("repo", full),
            "node_id": f"R_{seeded.token('github-repo', full, length=16)}",
            "name": repo.name,
            "full_name": full,
            "private": repo.private,
            "owner": account,
            "description": repo.description,
            "html_url": f"https://github.com/{full}",
            "url": f"{API}/repos/{full}",
            "default_branch": "main",
            "archived": False,
            "created_at": github_time(repo.created_at),
            "pushed_at": github_time(max(pushed, default=repo.created_at)),
            "updated_at": github_time(max(pushed, default=repo.created_at)),
        }
    chosen = {r.key for r in spec.repositories if r.selected}
    out.statics["github/installation.json"] = {
        "id": number_id("installation", spec.account),
        "app_id": 100_000,
        "app_slug": "autonoetic-mock",
        "account": account,
        "repository_selection": "selected",
        "permissions": PERMISSIONS,
        "events": ["issues", "pull_request", "push", "release", "repository"],
        "created_at": github_time(spec.connect_at),
        "updated_at": github_time(spec.connect_at),
        "suspended_at": None,
    }
    selected = [r for k, r in repositories.items() if k in chosen]
    out.statics["github/repositories.json"] = {
        "total_count": len(selected),
        "repository_selection": "selected",
        "repositories": selected,
    }
    out.statics["github/selection.json"] = {
        "selected": [r["full_name"] for r in selected],
        "not_selected": [r["full_name"] for k, r in repositories.items() if k not in chosen],
        "connected_at": spec.connect_at.isoformat(),
        "logins": {login: person for person, login in sorted(spec.logins.items())},
    }

    for issue in spec.issues:
        home = repositories[issue.repo]
        body = {
            "id": number_id("issue", home["full_name"], str(issue.number)),
            "node_id": f"I_{seeded.token('issue', home['full_name'], str(issue.number), length=16)}",  # noqa: E501
            "number": issue.number,
            "title": issue.title,
            "body": issue.body,
            "state": "open",
            "state_reason": None,
            "user": user(issue.author),
            "assignee": user(issue.assignee) if issue.assignee else None,
            "assignees": [user(issue.assignee)] if issue.assignee else [],
            "labels": [
                {"id": number_id("label", issue.repo, name), "name": name} for name in issue.labels
            ],
            "comments": 0,
            "created_at": github_time(issue.created_at),
            "updated_at": github_time(issue.created_at),
            "closed_at": None,
            "html_url": f"{home['html_url']}/issues/{issue.number}",
            "url": f"{home['url']}/issues/{issue.number}",
            "repository_url": home["url"],
        }
        states = [(issue.created_at, body, "opened", issue.author)]
        if issue.closed_at:
            closed = github_time(issue.closed_at)
            states.append(
                (
                    issue.closed_at,
                    {
                        **body,
                        "state": "closed",
                        "state_reason": "completed",
                        "closed_at": closed,
                        "updated_at": closed,
                    },
                    "closed",
                    issue.assignee or issue.author,
                )
            )
        if issue.reopened_at:
            reopened = github_time(issue.reopened_at)
            states.append(
                (
                    issue.reopened_at,
                    {**body, "state_reason": "reopened", "updated_at": reopened},
                    "reopened",
                    issue.author,
                )
            )
        source = f"github:{issue.repo}/issues/{issue.number}"
        _add(
            out, "github", source, "issue", home["full_name"], str(issue.number),
            issue.repo in chosen, states,
        )  # fmt: skip

    for pull in spec.pulls:
        home = repositories[pull.repo]
        head = seeded.hex("pull-head", home["full_name"], str(pull.number), length=40)
        body = {
            "id": number_id("pull", home["full_name"], str(pull.number)),
            "node_id": f"PR_{seeded.token('pull', home['full_name'], str(pull.number), length=16)}",
            "number": pull.number,
            "title": pull.title,
            "body": pull.body,
            "state": "open",
            "draft": False,
            "user": user(pull.author),
            "labels": [],
            "head": {"ref": pull.branch, "sha": head},
            "base": {"ref": "main"},
            "merged_at": None,
            "merge_commit_sha": None,
            "created_at": github_time(pull.created_at),
            "updated_at": github_time(pull.created_at),
            "closed_at": None,
            "html_url": f"{home['html_url']}/pull/{pull.number}",
            "url": f"{home['url']}/pulls/{pull.number}",
        }
        states = [(pull.created_at, body, "opened", pull.author)]
        ended = pull.merged_at or pull.closed_at
        if ended:
            stamp = github_time(ended)
            merged = pull.merged_at is not None
            states.append(
                (
                    ended,
                    {
                        **body,
                        "state": "closed",
                        "closed_at": stamp,
                        "updated_at": stamp,
                        "merged_at": stamp if merged else None,
                        "merge_commit_sha": seeded.hex("merge", head, length=40)
                        if merged
                        else None,
                    },
                    "merged" if merged else "closed",
                    pull.author,
                )
            )
        source = f"github:{pull.repo}/pulls/{pull.number}"
        _add(
            out, "github", source, "pull", home["full_name"], str(pull.number),
            pull.repo in chosen, states,
        )  # fmt: skip

    parents: dict[str, str] = {}
    for commit in sorted(spec.commits, key=lambda c: c.at):
        home = repositories[commit.repo]
        stamp = github_time(commit.at)
        sha = seeded.hex("commit", home["full_name"], stamp, commit.message, length=40)
        person = people[commit.author]
        signature = {"name": person.name, "email": person.email, "date": stamp}
        body = {
            "sha": sha,
            "node_id": f"C_{seeded.token('commit', sha, length=16)}",
            "commit": {
                "author": signature,
                "committer": signature,
                "message": commit.message,
                "comment_count": 0,
                "url": f"{home['url']}/git/commits/{sha}",
            },
            "author": user(commit.author),
            "committer": user(commit.author),
            "parents": [{"sha": parents[commit.repo]}] if commit.repo in parents else [],
            "html_url": f"{home['html_url']}/commit/{sha}",
            "url": f"{home['url']}/commits/{sha}",
        }
        parents[commit.repo] = sha
        _add(
            out, "github", f"github:{commit.repo}/commits/{sha[:12]}", "commit",
            home["full_name"], sha, commit.repo in chosen,
            [(commit.at, body, "pushed", commit.author)],
        )  # fmt: skip

    for release in spec.releases:
        home = repositories[release.repo]
        stamp = github_time(release.at)
        body = {
            "id": number_id("release", home["full_name"], release.tag),
            "tag_name": release.tag,
            "target_commitish": "main",
            "name": release.name,
            "body": release.body,
            "draft": False,
            "prerelease": False,
            "author": user(release.author),
            "created_at": stamp,
            "published_at": stamp,
            "html_url": f"{home['html_url']}/releases/tag/{release.tag}",
        }
        _add(
            out, "github", f"github:{release.repo}/releases/{release.tag}", "release",
            home["full_name"], release.tag, release.repo in chosen,
            [(release.at, body, "published", release.author)],
        )  # fmt: skip


def render_fixtures(bundle: WorldSpecBundle, spec: Mvp3Spec) -> Fixtures:
    out = Fixtures()
    seeded = Seeded(bundle.world.seed)
    _render_tasks(out, spec.tasks, seeded)
    _render_contacts(out, spec.contacts, seeded)
    _render_github(out, spec.github, seeded, {p.person_id: p for p in bundle.persona.people})
    return out


# --- files ------------------------------------------------------------------------------------


def files(fixtures: Fixtures) -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    """``(JSON documents, JSON-lines files)`` of the three folders, paths relative to the world.

    Items of an unselected list or repository are written too, so a mock provider can prove
    that the app never asks for them; ``selection.json`` says which are selected."""
    documents: dict[str, Any] = deepcopy(fixtures.statics)
    changes: dict[str, list[dict[str, Any]]] = {
        "tasks/changes.jsonl": [], "contacts/changes.jsonl": [], "github/changes.jsonl": []
    }  # fmt: skip
    for entry in documents["tasks/tasklists.json"]["items"]:
        documents[f"tasks/tasks/{entry['id']}.json"] = {"kind": "tasks#tasks", "items": []}
    documents["contacts/connections.json"] = {"connections": [], "totalItems": 0}
    documents["contacts/selection.json"] = {
        "person_fields": ["names", "emailAddresses", "organizations"],
        "connected_at": fixtures.connect["contacts"].isoformat(),
    }
    names = {"issue": "issues", "pull": "pulls", "commit": "commits", "release": "releases"}
    selection = documents["github/selection.json"]
    for full in [*selection["selected"], *selection["not_selected"]]:
        for name in names.values():
            documents[f"github/repos/{full}/{name}.json"] = []
    for revision in sorted(fixtures.all(), key=lambda r: (r.changed_at, r.source, r.number)):
        if revision.kind == "task":
            path, target = f"tasks/tasks/{revision.container}.json", "items"
        elif revision.kind == "contact":
            path, target = "contacts/connections.json", "connections"
        else:
            path = f"github/repos/{revision.container}/{names[revision.kind]}.json"
            target = ""
        provider = path.partition("/")[0]
        if revision.number == 1 and revision.changed_at <= fixtures.connect[provider]:
            rows = documents[path][target] if target else documents[path]
            rows.append(revision.resource)
        else:
            changes[f"{provider}/changes.jsonl"].append(
                {
                    "source": revision.source,
                    "at": revision.at.isoformat(),
                    "kind": revision.kind,
                    "op": revision.op,
                    "revision": revision.number,
                    "container": revision.container,
                    "item_id": revision.item_id,
                    "selected": revision.selected,
                    "resource": revision.resource,
                }
            )
    for rows in changes.values():
        for seq, row in enumerate(rows, start=1):
            row["seq"] = seq
    contacts = documents["contacts/connections.json"]
    contacts["totalItems"] = len(contacts["connections"])
    return documents, changes


# --- fields and ledger statements ---------------------------------------------------------------


def field_value(resource: Any, path: str) -> Any:
    """``emailAddresses.0.value`` in a resource; None when it isn't there."""
    for part in path.split("."):
        if isinstance(resource, list):
            resource = resource[int(part)] if int(part) < len(resource) else None
        elif isinstance(resource, dict):
            resource = resource.get(part)
        else:
            return None
    return resource


def _shown(revision: Revision) -> dict[str, tuple[str, Any, str]]:
    """What the item shows: field path -> (predicate, value, display)."""
    r, out = revision.resource, {}
    if revision.kind == "task":
        if r.get("deleted"):
            return {}
        if r.get("due"):
            day = date.fromisoformat(r["due"][:10])
            out["due"] = ("due_date", day.isoformat(), day_text(day))
        status = "completed" if r["status"] == "completed" else "open"
        out["status"] = ("milestone_status", status, status)
    elif revision.kind == "contact":
        if r["metadata"].get("deleted"):
            return {}
        for i, address in enumerate(r.get("emailAddresses", [])):
            out[f"emailAddresses.{i}.value"] = ("email_of", address["value"], address["value"])
        for i, organization in enumerate(r.get("organizations", [])):
            name = organization["name"]
            out[f"organizations.{i}.name"] = ("member_of", name, name)
    elif revision.kind == "issue":
        out["state"] = ("milestone_status", r["state"], r["state"])
    elif revision.kind == "pull":
        state = "merged" if r["merged_at"] else r["state"]
        path = "merged_at" if r["merged_at"] else "state"
        out[path] = ("milestone_status", state, state)
    elif revision.kind == "release":
        out["tag_name"] = ("project_status", r["tag_name"], f"released {r['tag_name']}")
    return out


AUTHORITY = {
    "task": "user_explicit",  # the user's own list
    "contact": "user_explicit",  # the user's own address book
    "issue": "system_of_record",
    "pull": "system_of_record",
    "release": "system_of_record",
}


def statements(
    fixtures: Fixtures, subjects: dict[str, str], tracked: dict[str, dict[str, str]]
) -> list[dict[str, Any]]:
    """The ledger rows of the three providers. ``subjects`` maps a source to its person or
    project; ``tracked`` gives a task's linked ledger fact or commitment."""
    rows: list[dict[str, Any]] = []
    for source, revisions in sorted(fixtures.revisions.items()):
        if not revisions[0].selected or revisions[0].kind == "commit":
            continue
        open_rows: dict[tuple[str, str], dict[str, Any]] = {}
        for revision in revisions:
            shown = {(p, v): (path, d) for path, (p, v, d) in _shown(revision).items()}
            for key in [k for k in open_rows if k not in shown]:
                open_rows.pop(key)["holds"][-1]["until"] = revision.at.isoformat()
            for key, (path, display) in shown.items():
                if key in open_rows:
                    continue
                row = next(
                    (
                        x
                        for x in rows
                        if x["source"] == source and (x["predicate"], x["value"]) == key
                    ),
                    None,
                )
                if row is None:
                    row = {
                        "type": "statement",
                        "source": source,
                        "subject": subjects.get(source),
                        "predicate": key[0],
                        "value": key[1],
                        "display": display,
                        "authority": AUTHORITY[revision.kind],
                        "tracks": tracked.get(source) if key[0] == "due_date" else None,
                        "holds": [],
                    }
                    rows.append(row)
                row["holds"].append(
                    {
                        "from": revision.at.isoformat(),
                        "until": None,
                        "revision": revision.number,
                        "field": path,
                    }
                )
                open_rows[key] = row
    return rows


__all__ = [
    "Fixtures",
    "Revision",
    "day_text",
    "field_value",
    "files",
    "render_fixtures",
    "statements",
]
