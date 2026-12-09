"""Authenticated provider HTTP calls with classification, one refresh on 401, and retries."""

import random
from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Any, Protocol

import httpx

from autonoetic.connectors.sdk.errors import (
    AuthProviderError,
    CursorInvalidError,
    MalformedResponseError,
    NotFoundProviderError,
    PermissionProviderError,
    ProviderError,
    RetryableProviderError,
)
from autonoetic.connectors.sdk.retry import RetryPolicy, call_with_retries, parse_retry_after


class TokenSource(Protocol):
    def access_token(self) -> str: ...

    def refresh(self) -> str: ...


# Provider hook: return a specific error for a response, or None to use the default mapping.
Classifier = Callable[[httpx.Response, Any], ProviderError | None]


def default_classify(response: httpx.Response, body: Any, now: datetime) -> ProviderError | None:
    status = response.status_code
    if status < 400:
        return None
    retry_after = parse_retry_after(response.headers.get("Retry-After"), now)
    if status in (408, 429) or status >= 500:
        return RetryableProviderError(f"http_{status}", retry_after_s=retry_after)
    if status == 401:
        return AuthProviderError("unauthorized")
    if status == 403:
        return PermissionProviderError("forbidden")
    if status == 404:
        return NotFoundProviderError("not_found")
    if status == 410:
        return CursorInvalidError("gone")
    return MalformedResponseError(f"http_{status}")


class ProviderHttp:
    def __init__(
        self,
        client: httpx.Client,
        tokens: TokenSource,
        *,
        now: Callable[[], datetime],
        sleep: Callable[[float], None],
        policy: RetryPolicy | None = None,
        classify: Classifier | None = None,
        rand: Callable[[], float] = random.random,
    ) -> None:
        self._client = client
        self._tokens = tokens
        self._now = now
        self._sleep = sleep
        self._policy = policy or RetryPolicy()
        self._classify = classify
        self._rand = rand

    def get_json(self, url: str, params: Mapping[str, str | int | bool] | None = None) -> Any:
        return call_with_retries(
            lambda: self._get_once(url, params),
            policy=self._policy,
            sleep=self._sleep,
            rand=self._rand,
        )

    def get_bytes(self, url: str, params: Mapping[str, str | int | bool] | None = None) -> bytes:
        """The raw body of a download or export, with the same refresh, classification and
        retries as ``get_json``; an error body is still read as JSON to classify it."""
        return call_with_retries(
            lambda: self._fetch(url, params).content,
            policy=self._policy,
            sleep=self._sleep,
            rand=self._rand,
        )

    def post_json(
        self,
        url: str,
        body: Mapping[str, Any],
        params: Mapping[str, str | int | bool] | None = None,
    ) -> Any:
        """An authenticated POST with a JSON body (push channels, MVP2 11), with the same
        refresh, classification and retries as ``get_json``. Returns the JSON answer, or None
        for an empty one (``channels.stop`` answers 204)."""
        return call_with_retries(
            lambda: self._parse(self._fetch(url, params, json_body=body)),
            policy=self._policy,
            sleep=self._sleep,
            rand=self._rand,
        )

    def _get_once(self, url: str, params: Mapping[str, str | int | bool] | None) -> Any:
        body = self._parse(self._fetch(url, params))
        if body is None:
            raise MalformedResponseError("malformed_body", "response is not JSON")
        return body

    def _fetch(
        self,
        url: str,
        params: Mapping[str, str | int | bool] | None,
        *,
        json_body: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        """One authenticated GET (or POST with ``json_body``), refreshed once on 401; raises
        the classified error."""
        response = self._send(url, params, self._tokens.access_token(), json_body)
        if response.status_code == 401:
            # One refresh, then retry immediately. A second 401 means the grant is gone.
            response = self._send(url, params, self._tokens.refresh(), json_body)
            if response.status_code == 401:
                raise AuthProviderError("unauthorized_after_refresh")
        if response.status_code >= 400:
            body = self._parse(response)
            error = self._classify(response, body) if self._classify else None
            error = error or default_classify(response, body, self._now())
            if error is not None:
                raise error
        return response

    def _send(
        self,
        url: str,
        params: Mapping[str, str | int | bool] | None,
        token: str,
        json_body: Mapping[str, Any] | None = None,
    ) -> httpx.Response:
        headers = {"Authorization": f"Bearer {token}"}
        try:
            if json_body is not None:
                return self._client.post(
                    url, params=dict(params or {}), json=dict(json_body), headers=headers
                )
            return self._client.get(url, params=dict(params or {}), headers=headers)
        except httpx.TimeoutException as exc:
            raise RetryableProviderError("timeout", "provider timed out") from exc
        except httpx.TransportError as exc:
            raise RetryableProviderError("transport_error", type(exc).__name__) from exc

    @staticmethod
    def _parse(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return None
