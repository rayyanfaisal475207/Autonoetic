"""Build connector configuration from settings."""

import httpx

from autonoetic.api.rate_limits import store_from
from autonoetic.calendar.service import CalendarRuntime
from autonoetic.config import Settings
from autonoetic.connectors.github.app_auth import API_VERSION, load_private_key
from autonoetic.connectors.gmail.policy import GmailPolicy
from autonoetic.connectors.sdk.crypto import Keyring, KeyringError
from autonoetic.connectors.sdk.oauth import OAuthClientConfig
from autonoetic.contacts.service import ContactsRuntime
from autonoetic.drive.service import DriveRuntime
from autonoetic.github.service import GitHubRuntime, github_oauth
from autonoetic.gmail.service import GmailRuntime
from autonoetic.tasks.service import TasksRuntime


def keyring_from(settings: Settings) -> Keyring:
    if settings.token_keys is None:
        raise KeyringError("set AUTONOETIC_TOKEN_KEYS to encrypt OAuth tokens")
    return Keyring.from_spec(settings.token_keys.get_secret_value(), settings.active_token_key_id)


def google_oauth_from(settings: Settings) -> OAuthClientConfig:
    if not settings.google_client_id:
        raise ValueError("set AUTONOETIC_GOOGLE_CLIENT_ID to connect Google accounts")
    return OAuthClientConfig(
        provider="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        authorize_url=settings.google_authorize_url,
        token_url=settings.google_token_url,
        revoke_url=settings.google_revoke_url,
        redirect_uri=settings.google_redirect_uri,
    )


def drive_runtime_from(settings: Settings, http: httpx.Client | None = None) -> DriveRuntime | None:
    """The worker's Google Drive runtime (same OAuth client and token as Calendar), or None
    when Google isn't configured."""
    if not settings.google_client_id:
        return None
    if settings.token_keys is None or not settings.token_keys.get_secret_value():
        return None
    return DriveRuntime(
        keyring=keyring_from(settings),
        oauth=google_oauth_from(settings),
        http=http or httpx.Client(timeout=settings.provider_timeout_s),
        api_base=settings.google_drive_api_base,
    )


def tasks_runtime_from(settings: Settings, http: httpx.Client | None = None) -> TasksRuntime | None:
    """The worker's Google Tasks runtime (same OAuth client and token as Calendar), or None
    when Google isn't configured."""
    if not settings.google_client_id:
        return None
    if settings.token_keys is None or not settings.token_keys.get_secret_value():
        return None
    return TasksRuntime(
        keyring=keyring_from(settings),
        oauth=google_oauth_from(settings),
        http=http or httpx.Client(timeout=settings.provider_timeout_s),
        api_base=settings.google_tasks_api_base,
    )


def contacts_runtime_from(
    settings: Settings, http: httpx.Client | None = None
) -> ContactsRuntime | None:
    """The worker's Google Contacts runtime (same OAuth client and token as Calendar), or None
    when Google isn't configured."""
    if not settings.google_client_id:
        return None
    if settings.token_keys is None or not settings.token_keys.get_secret_value():
        return None
    return ContactsRuntime(
        keyring=keyring_from(settings),
        oauth=google_oauth_from(settings),
        http=http or httpx.Client(timeout=settings.provider_timeout_s),
        api_base=settings.google_people_api_base,
    )


def gmail_runtime_from(settings: Settings, http: httpx.Client | None = None) -> GmailRuntime | None:
    """The worker's Gmail runtime (same OAuth client and token as Calendar), or None when
    Google isn't configured."""
    if not settings.google_client_id:
        return None
    if settings.token_keys is None or not settings.token_keys.get_secret_value():
        return None
    return GmailRuntime(
        keyring=keyring_from(settings),
        oauth=google_oauth_from(settings),
        http=http or httpx.Client(timeout=settings.provider_timeout_s),
        api_base=settings.google_gmail_api_base,
        policy=GmailPolicy.from_settings(settings),
        quota_store=store_from(settings),  # Redis, shared by every worker
    )


def calendar_runtime_from(
    settings: Settings, http: httpx.Client | None = None
) -> CalendarRuntime | None:
    """The worker's Google Calendar runtime, or None when Google isn't configured."""
    if not settings.google_client_id:
        return None
    if settings.token_keys is None or not settings.token_keys.get_secret_value():
        return None
    return CalendarRuntime(
        keyring=keyring_from(settings),
        oauth=google_oauth_from(settings),
        http=http or httpx.Client(timeout=settings.provider_timeout_s),
        api_base=settings.google_calendar_api_base,
        window_days=settings.calendar_window_days,
    )


def github_runtime_from(
    settings: Settings, http: httpx.Client | None = None
) -> GitHubRuntime | None:
    """The GitHub App runtime (MVP3 M3-04), or None when the App isn't configured. Its
    private key signs the App's JWT; the token keys protect the install flow's PKCE verifier."""
    if not settings.github_enabled or settings.github_app_private_key is None:
        return None
    if settings.token_keys is None or not settings.token_keys.get_secret_value():
        return None
    if settings.github_app_id is None or not settings.github_app_slug:
        return None
    return GitHubRuntime(
        http=http
        or httpx.Client(
            timeout=settings.provider_timeout_s,
            headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": API_VERSION},
        ),
        app_id=settings.github_app_id,
        app_slug=settings.github_app_slug,
        private_key=load_private_key(settings.github_app_private_key.get_secret_value()),
        oauth=github_oauth(
            web_base=settings.github_web_base,
            app_slug=settings.github_app_slug,
            client_id=settings.github_client_id or "",
            client_secret=settings.github_client_secret,
            redirect_uri=settings.github_redirect_uri,
        ),
        keyring=keyring_from(settings),
        api_base=settings.github_api_base,
        web_base=settings.github_web_base,
        webhooks=settings.github_webhooks_enabled,
    )
