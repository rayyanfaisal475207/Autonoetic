"""PostgreSQL roles (implementation plan, "Conventions → Tenancy").

Group roles are created by migrations (NOLOGIN). Login roles are members of the listed groups and
are created by ``autonoetic.db.bootstrap`` with passwords from the environment.

* ``app_rw``: the API and workers. No BYPASSRLS; every user-scoped row is filtered by RLS.
* ``eval_ro``: read-only evaluation access, limited to synthetic users.
* ``outbox_relay``: reads and marks unpublished outbox events for every user; nothing else.
* ``connector_rw``: reads and updates encrypted OAuth tokens in the ``secrets`` schema. Only the
  sync worker has it; the API can store tokens (through a definer function) but never read them.

Migrations run as the database owner (``app_owner`` in deployment, the container superuser
locally). Table owners bypass RLS, so the application never connects as the owner.
"""

from typing import NamedTuple

APP_RW = "app_rw"
EVAL_RO = "eval_ro"
OUTBOX_RELAY = "outbox_relay"
CONNECTOR_RW = "connector_rw"
GROUP_ROLES = (APP_RW, EVAL_RO, OUTBOX_RELAY, CONNECTOR_RW)


class LoginRole(NamedTuple):
    login: str
    groups: tuple[str, ...]


API_LOGIN = LoginRole("autonoetic_api", (APP_RW,))
EVAL_LOGIN = LoginRole("autonoetic_eval", (EVAL_RO,))
RELAY_LOGIN = LoginRole("autonoetic_relay", (OUTBOX_RELAY,))
SYNC_LOGIN = LoginRole("autonoetic_sync", (APP_RW, CONNECTOR_RW))
LOGIN_ROLES = (API_LOGIN, EVAL_LOGIN, RELAY_LOGIN, SYNC_LOGIN)
