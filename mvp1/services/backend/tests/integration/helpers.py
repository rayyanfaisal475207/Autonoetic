"""Shared setup for integration tests: two synthetic users with identical data."""

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from autonoetic_contracts.enums import DataClass
from autonoetic_contracts.ids import uuid7
from sqlalchemy import Engine, text

from autonoetic.auth.service import Registration, register
from autonoetic.db.engine import tenant_transaction
from autonoetic.db.models import ConnectedAccount, Source

PASSWORD = "correct horse battery staple"
START = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)


@dataclass(frozen=True)
class Database:
    owner: Engine
    app: Engine
    eval: Engine
    relay: Engine
    sync: Engine


def owner_rows(db: Database, sql: str, **params: Any) -> list[Any]:
    """Read as the table owner (bypasses RLS) to check what really is in the database."""
    with db.owner.connect() as conn:
        return list(conn.execute(text(sql), params))


@dataclass(frozen=True)
class Tenant:
    user_id: UUID
    email: str
    source_id: UUID
    account_id: UUID


def make_tenant(
    engine: Engine,
    now: datetime,
    *,
    label: str,
    data_class: DataClass = DataClass.SYNTHETIC,
) -> Tenant:
    """Register a user, then add a connected account and source with the same values for
    every tenant (identical names and container IDs, as the isolation suite requires)."""
    email = f"{label}-{secrets.token_hex(3)}@example.edu"
    user_id = register(
        engine,
        Registration(
            email=email,
            password=PASSWORD,
            display_name="Ali Khan",
            timezone="Asia/Karachi",
            product_consent_version="1.0",
            product_consent_text="Autonoetic product terms v1.0",
            data_class=data_class,
        ),
        now=now,
        allow_real_data=True,
    )
    account_id, source_id = uuid7(now), uuid7(now)
    with tenant_transaction(engine, user_id) as session:
        session.add(
            ConnectedAccount(
                id=account_id,
                user_id=user_id,
                provider="google",
                provider_account_hash="same-hash-for-everyone",
                scopes_granted=["calendar.readonly"],
                status="connected",
                oauth_mode="testing",
                created_at=now,
                row_version=1,
            )
        )
        session.flush()
        session.add(
            Source(
                id=source_id,
                user_id=user_id,
                connected_account_id=account_id,
                source_type="gcal_calendar",
                provider_container_id="primary",
                display_name="Primary calendar",
                connection_status="connected",
                retained_data_policy="usable",
                retrieval_blocked_reason="none",
                default_authority="system_of_record",
                default_reliability=0.9,
                default_sensitivity="normal",
                created_at=now,
                row_version=1,
            )
        )
    return Tenant(user_id=user_id, email=email, source_id=source_id, account_id=account_id)
