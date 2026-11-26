"""Extension sign-in, token refresh, revocation and connection test
(``/oauth/token``, ``/oauth/revoke``, ``/devices/register-check``, ``/compat``).

The only models in the extension contract allowed to carry tokens. The user and tenant are
always derived from the token on the backend, never from a client field.
"""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from autonoetic_contracts.ext.common import SemVer, VersionTag

_FROZEN = ConfigDict(extra="forbid", frozen=True)

OpaqueToken = Annotated[str, StringConstraints(min_length=16, max_length=4096)]
CodeVerifier = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._~-]{43,128}$")]
"""RFC 7636 PKCE code verifier."""

ACCESS_TOKEN_TTL_S = 15 * 60
REFRESH_TOKEN_TTL_S = 30 * 24 * 60 * 60


class AuthorizationCodeGrant(BaseModel):
    model_config = _FROZEN

    grant_type: Literal["authorization_code"]
    code: OpaqueToken
    code_verifier: CodeVerifier
    redirect_uri: Annotated[
        str, StringConstraints(pattern=r"^https://[a-p]{32}\.chromiumapp\.org/[A-Za-z0-9/_-]*$")
    ]
    install_id: UUID
    ext_version: SemVer
    contract_version: SemVer


class RefreshTokenGrant(BaseModel):
    model_config = _FROZEN

    grant_type: Literal["refresh_token"]
    refresh_token: OpaqueToken
    install_id: UUID


TokenRequest = Annotated[
    AuthorizationCodeGrant | RefreshTokenGrant, Field(discriminator="grant_type")
]
"""``POST /ext/v1/oauth/token``."""


class TokenResponse(BaseModel):
    """Access tokens live 15 minutes; refresh tokens 30 days and rotate on every use. Reusing a
    rotated refresh token revokes the whole token family."""

    model_config = _FROZEN

    access_token: OpaqueToken
    token_type: Literal["Bearer"]
    expires_in: Annotated[int, Field(ge=1, le=ACCESS_TOKEN_TTL_S)]
    refresh_token: OpaqueToken
    refresh_expires_in: Annotated[int, Field(ge=1, le=REFRESH_TOKEN_TTL_S)]
    device_id: UUID
    account_email: Annotated[str, StringConstraints(min_length=3, max_length=320)]


class RevokeRequest(BaseModel):
    """``POST /ext/v1/oauth/revoke``: sign-out and disconnect revoke the token family."""

    model_config = _FROZEN

    refresh_token: OpaqueToken
    install_id: UUID


class RegisterCheckResponse(BaseModel):
    """``POST /ext/v1/devices/register-check``: the connection test shown in onboarding."""

    model_config = _FROZEN

    device_id: UUID
    status: Literal["active"]
    server_time: AwareDatetime


class Compat(BaseModel):
    """``GET /ext/v1/compat?ext_version=&contract=``."""

    model_config = _FROZEN

    supported: bool
    min_contract: SemVer
    max_contract: SemVer
    deprecation: Annotated[str, StringConstraints(max_length=200)] | None = None
    config_version: VersionTag
