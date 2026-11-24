"""Build connector configuration from settings."""

from autonoetic.config import Settings
from autonoetic.connectors.sdk.crypto import Keyring, KeyringError
from autonoetic.connectors.sdk.oauth import OAuthClientConfig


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
