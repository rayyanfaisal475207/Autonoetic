"""PostgreSQL roles (implementation plan, "Conventions → Tenancy").

Group roles are created by the first migration (NOLOGIN). Login roles are members of exactly one
group and are created by ``autonoetic.db.bootstrap`` with passwords from the environment.

* ``app_rw``: the API and workers. No BYPASSRLS; every user-scoped row is filtered by RLS.
* ``eval_ro``: read-only evaluation access, limited to synthetic users.
* ``outbox_relay``: reads and marks unpublished outbox events for every user; nothing else.

Migrations run as the database owner (``app_owner`` in deployment, the container superuser
locally). Table owners bypass RLS, so the application never connects as the owner.
"""

from typing import NamedTuple

APP_RW = "app_rw"
EVAL_RO = "eval_ro"
OUTBOX_RELAY = "outbox_relay"
GROUP_ROLES = (APP_RW, EVAL_RO, OUTBOX_RELAY)


class LoginRole(NamedTuple):
    login: str
    group: str


API_LOGIN = LoginRole("autonoetic_api", APP_RW)
EVAL_LOGIN = LoginRole("autonoetic_eval", EVAL_RO)
RELAY_LOGIN = LoginRole("autonoetic_relay", OUTBOX_RELAY)
LOGIN_ROLES = (API_LOGIN, EVAL_LOGIN, RELAY_LOGIN)
