"""The authenticated request context.

``AuthContext`` is created once per request from a valid session and is immutable. Every
user-scoped repository call receives it, and ``tenant_transaction`` turns ``user_id`` into the
RLS tenant. Nothing a model or a client sends can change it.
"""

from dataclasses import dataclass
from uuid import UUID

from autonoetic_contracts.enums import DataClass


@dataclass(frozen=True, slots=True)
class AuthContext:
    user_id: UUID
    session_id: UUID
    data_class: DataClass

    @property
    def is_synthetic(self) -> bool:
        return self.data_class is DataClass.SYNTHETIC
