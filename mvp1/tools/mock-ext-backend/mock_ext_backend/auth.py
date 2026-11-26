"""Sign-in (PKCE), token refresh with rotation and family revocation, revocation, the
connection test and compatibility (``/ext/v1/oauth/*``, ``/devices/register-check``, ``/compat``).

The authorize page approves at once for the synthetic test user. Everything else follows the
contract: the user is derived from the token only, refresh tokens rotate on every use, and
reusing an old refresh token revokes the whole family.
"""

import base64
import hashlib
import re
import secrets
from datetime import timedelta
from typing import Annotated, Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

from autonoetic_contracts.errors import ErrorCode
from autonoetic_contracts.ext import EXT_CONTRACT_VERSION
from autonoetic_contracts.ext.auth import (
    ACCESS_TOKEN_TTL_S,
    REFRESH_TOKEN_TTL_S,
    AuthorizationCodeGrant,
    Compat,
    RefreshTokenGrant,
    RegisterCheckResponse,
    RevokeRequest,
    TokenRequest,
    TokenResponse,
)
from autonoetic_contracts.ext.compat import is_supported, supported_range
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import TypeAdapter, ValidationError

from mock_ext_backend import faults
from mock_ext_backend.context import Mock, get_mock
from mock_ext_backend.problems import ProblemError, as_object, validation_problem
from mock_ext_backend.state import ACCOUNT_EMAIL, AuthCode, Device, TokenFamily

router = APIRouter(prefix="/ext/v1")

CLIENT_ID = "autonoetic-extension"
AUTH_CODE_TTL_S = 60
REDIRECT_PATTERN = re.compile(r"^https://[a-p]{32}\.chromiumapp\.org/[A-Za-z0-9/_-]*$")
CHALLENGE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")
_TOKEN_REQUEST: TypeAdapter[AuthorizationCodeGrant | RefreshTokenGrant] = TypeAdapter(TokenRequest)

MockDep = Annotated[Mock, Depends(get_mock)]


def s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _issue(mock: Mock, device: Device) -> TokenResponse:
    now = mock.clock.now()
    family = TokenFamily(
        family_id=secrets.token_hex(8),
        device_id=device.device_id,
        refresh_token=secrets.token_urlsafe(48),
        refresh_expires_at=now + timedelta(seconds=REFRESH_TOKEN_TTL_S),
        access_token=secrets.token_urlsafe(32),
        access_expires_at=now + timedelta(seconds=ACCESS_TOKEN_TTL_S),
    )
    mock.state.families[family.family_id] = family
    return _response(family)


def _response(family: TokenFamily) -> TokenResponse:
    return TokenResponse(
        access_token=family.access_token,
        token_type="Bearer",  # noqa: S106 - a token type, not a secret
        expires_in=ACCESS_TOKEN_TTL_S,
        refresh_token=family.refresh_token,
        refresh_expires_in=REFRESH_TOKEN_TTL_S,
        device_id=family.device_id,
        account_email=ACCOUNT_EMAIL,
    )


def _family_for_refresh(mock: Mock, token: str) -> tuple[TokenFamily | None, bool]:
    """Return (family, is_reuse_of_a_rotated_token)."""
    for family in mock.state.families.values():
        if family.refresh_token == token:
            return family, False
        if token in family.rotated:
            return family, True
    return None, False


def authenticate(request: Request, mock: MockDep) -> Device:
    """Dependency for every authenticated route: bearer token -> device."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "a bearer access token is required")
    now = mock.clock.now()
    for family in mock.state.families.values():
        if family.access_token == token:
            if family.revoked or family.access_expires_at <= now:
                raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "the access token has expired")
            device = mock.state.devices[family.device_id]
            if device.status == "revoked":
                raise ProblemError(403, ErrorCode.DEVICE_REVOKED, "this browser was disconnected")
            if device.consent_status == "withdrawn" or device.disconnected:
                raise ProblemError(
                    403, ErrorCode.CONSENT_WITHDRAWN, "collection consent was withdrawn"
                )
            return device
    raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "unknown access token")


DeviceDep = Annotated[Device, Depends(authenticate)]


@router.get("/oauth/authorize")
async def authorize(
    request: Request,
    mock: MockDep,
    response_type: Annotated[str, Query()],
    client_id: Annotated[str, Query()],
    redirect_uri: Annotated[str, Query()],
    code_challenge: Annotated[str, Query()],
    code_challenge_method: Annotated[str, Query()],
    state: Annotated[str, Query(min_length=8, max_length=512)],
) -> RedirectResponse:
    await faults.apply(request, mock.state, "oauth/authorize")
    if response_type != "code" or client_id != CLIENT_ID:
        raise ProblemError(
            400, ErrorCode.VALIDATION_FAILED, "unsupported response_type or client_id"
        )
    if not REDIRECT_PATTERN.match(redirect_uri):
        raise ProblemError(400, ErrorCode.VALIDATION_FAILED, "redirect_uri must be the extension's")
    if code_challenge_method != "S256" or not CHALLENGE_PATTERN.match(code_challenge):
        raise ProblemError(400, ErrorCode.VALIDATION_FAILED, "PKCE S256 code_challenge is required")
    code = secrets.token_urlsafe(32)
    mock.state.auth_codes[code] = AuthCode(
        code=code,
        code_challenge=code_challenge,
        redirect_uri=redirect_uri,
        expires_at=mock.clock.now() + timedelta(seconds=AUTH_CODE_TTL_S),
    )
    return RedirectResponse(f"{redirect_uri}?{urlencode({'code': code, 'state': state})}", 302)


@router.post("/oauth/token")
async def token(request: Request, mock: MockDep) -> TokenResponse:
    await faults.apply(request, mock.state, "oauth/token")
    body = as_object(await request.json())
    try:
        grant = _TOKEN_REQUEST.validate_python(body)
    except ValidationError as error:
        raise validation_problem(error) from error

    if isinstance(grant, AuthorizationCodeGrant):
        if not is_supported(grant.contract_version, EXT_CONTRACT_VERSION):
            raise ProblemError(409, ErrorCode.CONTRACT_UNSUPPORTED, "update the extension")
        code = mock.state.auth_codes.get(grant.code)
        if (
            code is None
            or code.used
            or code.expires_at <= mock.clock.now()
            or code.redirect_uri != grant.redirect_uri
            or s256(grant.code_verifier) != code.code_challenge
        ):
            raise ProblemError(400, ErrorCode.VALIDATION_FAILED, "invalid_grant")
        code.used = True
        device = _device_for(mock, grant)
        return _issue(mock, device)

    family, reuse = _family_for_refresh(mock, grant.refresh_token)
    if family is None or family.revoked:
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "invalid refresh token")
    if reuse:
        family.revoked = True
        raise ProblemError(
            401, ErrorCode.UNAUTHENTICATED, "refresh token reuse: the session was revoked"
        )
    if family.refresh_expires_at <= mock.clock.now():
        raise ProblemError(401, ErrorCode.UNAUTHENTICATED, "the refresh token has expired")
    if mock.state.devices[family.device_id].install_id != grant.install_id:
        raise ProblemError(
            401, ErrorCode.UNAUTHENTICATED, "the refresh token belongs to another install"
        )
    now = mock.clock.now()
    family.rotated.add(family.refresh_token)
    family.refresh_token = secrets.token_urlsafe(48)
    family.refresh_expires_at = now + timedelta(seconds=REFRESH_TOKEN_TTL_S)
    family.access_token = secrets.token_urlsafe(32)
    family.access_expires_at = now + timedelta(seconds=ACCESS_TOKEN_TTL_S)
    return _response(family)


def _device_for(mock: Mock, grant: AuthorizationCodeGrant) -> Device:
    for device in mock.state.devices.values():
        if device.install_id == grant.install_id:
            # Signing in again starts a new authorized period.
            device.status = "active"
            device.consent_status = "active"
            device.disconnected = False
            device.ext_version = grant.ext_version
            device.contract_version = grant.contract_version
            return device
    device = Device(
        device_id=uuid4(),
        install_id=grant.install_id,
        ext_version=grant.ext_version,
        contract_version=grant.contract_version,
        registered_at=mock.clock.now(),
    )
    mock.state.devices[device.device_id] = device
    return device


@router.post("/oauth/revoke", status_code=204)
async def revoke(request: Request, mock: MockDep) -> Response:
    await faults.apply(request, mock.state, "oauth/revoke")
    try:
        body = RevokeRequest.model_validate(as_object(await request.json()))
    except ValidationError as error:
        raise validation_problem(error) from error
    family, _ = _family_for_refresh(mock, body.refresh_token)
    if family is not None:
        family.revoked = True
    # Always 204: the answer never reveals whether the token existed.
    return Response(status_code=204)


@router.post("/devices/register-check")
async def register_check(
    request: Request, mock: MockDep, device: DeviceDep
) -> RegisterCheckResponse:
    await faults.apply(request, mock.state, "devices/register-check")
    return RegisterCheckResponse(
        device_id=device.device_id, status="active", server_time=mock.clock.now()
    )


@router.get("/compat")
async def compat(
    request: Request,
    mock: MockDep,
    contract: Annotated[str, Query(pattern=r"^\d+\.\d+\.\d+$")],
    ext_version: Annotated[str | None, Query()] = None,
) -> Compat:
    await faults.apply(request, mock.state, "compat")
    low, high = supported_range(EXT_CONTRACT_VERSION)
    return Compat(
        supported=is_supported(contract, EXT_CONTRACT_VERSION),
        min_contract=str(low),
        max_contract=str(high),
        config_version=mock.state.config.config_version,
    )


def device_ids(mock: Mock) -> list[UUID]:
    return list(mock.state.devices)


def summary(mock: Mock) -> dict[str, Any]:
    return {
        "devices": [
            {
                "device_id": str(d.device_id),
                "install_id": str(d.install_id),
                "status": d.status,
                "consent_status": d.consent_status,
                "disconnected": d.disconnected,
            }
            for d in mock.state.devices.values()
        ],
        "token_families": [
            {"family_id": f.family_id, "revoked": f.revoked, "rotations": len(f.rotated)}
            for f in mock.state.families.values()
        ],
    }
