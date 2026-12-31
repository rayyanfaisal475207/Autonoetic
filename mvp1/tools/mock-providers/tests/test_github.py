"""The mock GitHub App: App JWT, installation tokens, listings, install flow, webhooks (M3-04)."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from fastapi.testclient import TestClient

from autonoetic_mock_providers import SMOKE_WORLD, Fault, MockState, create_app
from autonoetic_mock_providers.github import GitHubState, github_delivery, sign_body

API = "/github/api"
WEB = "/github/web"
REPO = "acme-labs/web-portal"
HIDDEN = "acme-labs/infra-notes"
INSTALLATION = 4100001
NOW = datetime(2026, 1, 12, 9, 0, tzinfo=UTC)


@pytest.fixture
def state() -> MockState:
    mock = MockState.from_world(SMOKE_WORLD)
    mock.now = NOW
    return mock


@pytest.fixture
def client(state: MockState) -> TestClient:
    return TestClient(create_app(state))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def app_jwt(github: GitHubState, *, iat: datetime = NOW, lifetime_s: int = 540) -> str:
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claims = {
        "iat": int((iat - timedelta(seconds=60)).timestamp()),
        "exp": int((iat + timedelta(seconds=lifetime_s)).timestamp()),
        "iss": str(github.app_id),
    }
    body = _b64(json.dumps(claims).encode())
    signature = github.key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{body}.{_b64(signature)}"


def token(client: TestClient, state: MockState, permissions: dict[str, str] | None = None) -> str:
    answer = client.post(
        f"{API}/app/installations/{INSTALLATION}/access_tokens",
        json={"permissions": permissions} if permissions else None,
        headers={"Authorization": f"Bearer {app_jwt(state.github)}"},
    )
    assert answer.status_code == 201, answer.text
    return str(answer.json()["token"])


def auth(client: TestClient, state: MockState) -> dict[str, str]:
    return {"Authorization": f"Bearer {token(client, state)}"}


def get(client: TestClient, path: str, headers: dict[str, str], **params: Any) -> Any:
    answer = client.get(f"{API}{path}", params=params, headers=headers)
    assert answer.status_code == 200, answer.text
    return answer.json()


# --- the App -------------------------------------------------------------------------------


def test_the_fixture_installation_is_read_only(state: MockState) -> None:
    installation = state.github.installation
    assert installation is not None and installation["id"] == INSTALLATION
    assert set(installation["permissions"].values()) == {"read"}
    assert state.github.selected == [REPO]


def test_an_installation_token_needs_the_apps_jwt(client: TestClient, state: MockState) -> None:
    url = f"{API}/app/installations/{INSTALLATION}/access_tokens"
    assert client.post(url, headers={"Authorization": "Bearer nope"}).status_code == 401
    too_long = app_jwt(state.github, lifetime_s=3600)
    assert client.post(url, headers={"Authorization": f"Bearer {too_long}"}).status_code == 401
    stale = app_jwt(state.github, iat=NOW - timedelta(hours=1))
    assert client.post(url, headers={"Authorization": f"Bearer {stale}"}).status_code == 401
    granted = client.post(url, headers={"Authorization": f"Bearer {app_jwt(state.github)}"})
    assert granted.status_code == 201
    body = granted.json()
    assert body["token"].startswith("ghs_")
    assert body["expires_at"] == "2026-01-12T10:00:00Z"  # one hour on the mock clock


def test_a_token_may_narrow_but_never_widen_permissions(
    client: TestClient, state: MockState
) -> None:
    url = f"{API}/app/installations/{INSTALLATION}/access_tokens"
    jwt = {"Authorization": f"Bearer {app_jwt(state.github)}"}
    narrowed = client.post(url, json={"permissions": {"issues": "read"}}, headers=jwt)
    assert narrowed.status_code == 201 and narrowed.json()["permissions"] == {"issues": "read"}
    widened = client.post(url, json={"permissions": {"issues": "write"}}, headers=jwt)
    assert widened.status_code == 422
    assert set(widened.json()) == {"message", "documentation_url"}  # GitHub's error shape


def test_a_token_expires_after_an_hour(client: TestClient, state: MockState) -> None:
    headers = auth(client, state)
    assert client.get(f"{API}/installation/repositories", headers=headers).status_code == 200
    state.now = NOW + timedelta(hours=1, seconds=1)
    assert client.get(f"{API}/installation/repositories", headers=headers).status_code == 401


def test_suspended_and_uninstalled_installations_mint_no_token(
    client: TestClient, state: MockState
) -> None:
    url = f"{API}/app/installations/{INSTALLATION}/access_tokens"
    headers = auth(client, state)
    state.github.apply_change({"op": "suspend"})
    jwt = {"Authorization": f"Bearer {app_jwt(state.github)}"}
    assert client.post(url, headers=jwt).status_code == 403
    assert client.get(f"{API}/repos/{REPO}", headers=headers).status_code == 401
    state.github.apply_change({"op": "unsuspend"})
    state.github.apply_change({"op": "uninstall"})
    assert client.post(url, headers=jwt).status_code == 404


# --- repositories --------------------------------------------------------------------------


def test_only_covered_repositories_are_listed_or_readable(
    client: TestClient, state: MockState
) -> None:
    headers = auth(client, state)
    body = get(client, "/installation/repositories", headers)
    assert [r["full_name"] for r in body["repositories"]] == [REPO]
    assert body["repository_selection"] == "selected"
    assert client.get(f"{API}/repos/{HIDDEN}/issues", headers=headers).status_code == 404
    assert client.get(f"{API}/repos/{HIDDEN}", headers=headers).status_code == 404
    state.github.apply_change({"op": "remove_repository", "full_name": REPO})
    assert client.get(f"{API}/repos/{REPO}", headers=headers).status_code == 404
    state.github.apply_change({"op": "add_repository", "full_name": HIDDEN})
    assert get(client, f"/repos/{HIDDEN}/issues", headers)[0]["number"] == 1


def test_issues_list_pull_requests_too_and_filter_by_state_and_since(
    client: TestClient, state: MockState
) -> None:
    headers = auth(client, state)
    open_only = get(client, f"/repos/{REPO}/issues", headers)
    assert [i["number"] for i in open_only] == [12]
    every = get(client, f"/repos/{REPO}/issues", headers, state="all", sort="updated")
    assert [i["number"] for i in every] == [13, 12, 9]  # newest update first
    pull = every[0]
    assert "pull_request" in pull and "head" not in pull and "merged_at" not in pull
    since = get(client, f"/repos/{REPO}/issues", headers, state="all", since="2026-01-08T12:00:00Z")
    assert sorted(i["number"] for i in since) == [12, 13]


def test_pulls_commits_and_releases(client: TestClient, state: MockState) -> None:
    headers = auth(client, state)
    pulls = get(client, f"/repos/{REPO}/pulls", headers, state="all")
    assert [p["number"] for p in pulls] == [13] and pulls[0]["merged_at"]
    assert get(client, f"/repos/{REPO}/pulls", headers) == []  # open by default
    commits = get(client, f"/repos/{REPO}/commits", headers)
    assert [c["commit"]["message"].splitlines()[0] for c in commits][:1] == [
        "Accept + in sign-in addresses"
    ]
    recent = get(client, f"/repos/{REPO}/commits", headers, since="2026-01-07T00:00:00Z")
    assert len(recent) == 2
    releases = get(client, f"/repos/{REPO}/releases", headers)
    assert [r["tag_name"] for r in releases] == ["v1.4.0"]  # the draft is hidden


def test_listings_page_with_a_link_header(client: TestClient, state: MockState) -> None:
    headers = auth(client, state)
    first = client.get(
        f"{API}/repos/{REPO}/issues", params={"state": "all", "per_page": 2}, headers=headers
    )
    assert len(first.json()) == 2 and 'rel="next"' in first.headers["Link"]
    second = client.get(
        f"{API}/repos/{REPO}/issues",
        params={"state": "all", "per_page": 2, "page": 2},
        headers=headers,
    )
    assert len(second.json()) == 1 and "Link" not in second.headers


# --- faults --------------------------------------------------------------------------------


def test_rate_limits_answer_as_github_does(client: TestClient, state: MockState) -> None:
    headers = auth(client, state)
    state.faults.append(Fault("rate_limit_403", path="/github/api/repos", retry_after_s=30))
    limited = client.get(f"{API}/repos/{REPO}/issues", headers=headers)
    assert limited.status_code == 403
    assert limited.headers["x-ratelimit-remaining"] == "0"
    assert int(limited.headers["x-ratelimit-reset"]) == int(NOW.timestamp()) + 30
    state.faults.append(Fault("rate_limit_429", path="/github/api/repos", retry_after_s=5))
    secondary = client.get(f"{API}/repos/{REPO}/issues", headers=headers)
    assert secondary.status_code == 429 and secondary.headers["Retry-After"] == "5"
    assert client.get(f"{API}/repos/{REPO}/issues", headers=headers).status_code == 200


def test_the_with_code_fault_adds_diffs_and_code(client: TestClient, state: MockState) -> None:
    headers = auth(client, state)
    state.faults.append(Fault("with_code", path="/commits"))
    commits = get(client, f"/repos/{REPO}/commits", headers)
    assert all("patch" in c["files"][0] and "stats" in c for c in commits)
    state.faults.append(Fault("with_code", path="/pulls"))
    assert "diff" in get(client, f"/repos/{REPO}/pulls", headers, state="all")[0]
    assert "files" not in get(client, f"/repos/{REPO}/commits", headers)[0]  # once only


# --- install flow --------------------------------------------------------------------------


def test_the_install_flow_returns_an_installation_and_a_code(
    client: TestClient, state: MockState
) -> None:
    state.github.setup_url = "http://localhost:8000/api/v1/connections/github/callback"
    redirect = client.get(
        f"{WEB}/apps/autonoetic-mock/installations/new",
        params={"state": "s-123"},
        follow_redirects=False,
    )
    assert redirect.status_code == 302
    location = urlparse(redirect.headers["location"])
    query = {k: v[0] for k, v in parse_qs(location.query).items()}
    assert location.path == "/api/v1/connections/github/callback"
    assert query["installation_id"] == str(INSTALLATION)
    assert query["setup_action"] == "install" and query["state"] == "s-123"
    form = {"client_id": state.github.client_id, "client_secret": state.github.client_secret}
    exchanged = client.post(f"{WEB}/login/oauth/access_token", data={**form, "code": query["code"]})
    user_token = exchanged.json()["access_token"]
    again = client.post(f"{WEB}/login/oauth/access_token", data={**form, "code": query["code"]})
    assert again.status_code == 200 and again.json() == {"error": "bad_verification_code"}
    listed = get(client, "/user/installations", {"Authorization": f"Bearer {user_token}"})
    assert [i["id"] for i in listed["installations"]] == [INSTALLATION]
    stranger = client.get(f"{API}/user/installations", headers={"Authorization": "Bearer x"})
    assert stranger.status_code == 401


def test_the_admin_route_configures_the_app(client: TestClient, state: MockState) -> None:
    body = client.post("/_admin/github/app", json={"setup_url": "http://x/cb"}).json()
    assert body["setup_url"] == "http://x/cb" == state.github.setup_url
    assert body["app_slug"] == "autonoetic-mock" and "PRIVATE KEY" in body["private_key"]


# --- webhooks ------------------------------------------------------------------------------


def test_deliveries_are_signed_with_the_webhook_secret() -> None:
    secret = "s3cret"
    headers, body = github_delivery(secret, "issues", {"installation": {"id": 1}})
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert headers["X-Hub-Signature-256"] == expected == sign_body(secret, body)
    assert headers["X-GitHub-Event"] == "issues" and headers["X-GitHub-Delivery"]
    forged, _ = github_delivery(secret, "issues", {"installation": {"id": 1}}, forged=True)
    assert forged["X-Hub-Signature-256"] != expected
    unsigned, _ = github_delivery(secret, "issues", {}, unsigned=True)
    assert "X-Hub-Signature-256" not in unsigned


def test_a_change_gives_the_webhook_github_sends(state: MockState) -> None:
    github = state.github
    issue = dict(
        github.items[(REPO, "issue", "12")], state="closed", updated_at="2026-01-12T09:00:00Z"
    )
    change = {"container": REPO, "kind": "issue", "item_id": 12, "op": "closed", "resource": issue}
    github.apply_change(change)
    event = github.webhook_for(change)
    assert event is not None and event[0] == "issues"
    assert event[1]["action"] == "closed" and event[1]["repository"]["full_name"] == REPO
    assert event[1]["installation"] == {"id": INSTALLATION}
    hidden = {"container": HIDDEN, "kind": "issue", "item_id": 1, "resource": {"number": 1}}
    assert github.webhook_for(hidden) is None  # GitHub says nothing about an uncovered repo
    removed = github.webhook_for({"op": "remove_repository", "full_name": REPO})
    assert removed is not None and removed[0] == "installation_repositories"


def test_a_world_without_github_has_no_installation(tmp_path: Path) -> None:
    github = GitHubState.from_world(tmp_path)
    assert github.installation is None and github.selected == []
