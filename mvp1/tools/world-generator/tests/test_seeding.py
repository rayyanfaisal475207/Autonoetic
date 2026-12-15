"""The seeding tool for synthetic Google test accounts (F12, A27), against the mock providers
only: every guard refuses before anything is written, the signed-in account must be the listed
one, and a seeded account holds the same mail and files as the world package."""

import base64
import json
import shutil
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from autonoetic.email import from_gmail
from autonoetic_mock_providers import MockServer, MockState
from autonoetic_mock_providers.state import OAuthClient

from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.google_build import build_google
from autonoetic_worldgen.seeding import (
    SEEDING_SCOPES,
    Endpoints,
    Seeder,
    SeedingRefusedError,
    main,
    make_plan,
    open_seeder,
)

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
ACCOUNT = "autonoetic.synthetic.dev02@example.com"
CLIENT_ID = "seeding-tool-test-client"
WRITES = ("/messages/import", "/labels", "/modify", "/trash", "/upload/", "/files/")


def jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("seeding") / "dev-02"
    shutil.copytree(DATASETS / "worlds" / "dev-02" / "spec", path / "spec")
    build_world(path)
    build_google(path)
    return path


@pytest.fixture
def mock() -> Iterator[MockServer]:
    state = MockState(oauth=OAuthClient(client_id=CLIENT_ID, client_secret="seeding-secret"))  # noqa: S106
    state.gmail.address = state.drive.account = ACCOUNT  # an empty synthetic account
    with MockServer(state) as server:
        yield server


@pytest.fixture
def files(tmp_path: Path, mock: MockServer) -> dict[str, Path]:
    client = tmp_path / "seeding-client.json"
    client.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": CLIENT_ID,
                    "client_secret": "seeding-secret",
                    "auth_uri": f"{mock.base_url}/o/oauth2/v2/auth",
                    "token_uri": f"{mock.base_url}/token",
                }
            }
        ),
        encoding="utf-8",
    )
    allow = tmp_path / "seeding-allowlist.txt"
    allow.write_text(f"# test accounts\n{ACCOUNT} dev-02\nother@example.com dev-01\n", "utf-8")
    return {"client": client, "allow": allow, "state": tmp_path / ".seeding"}


def consent(url: str) -> None:
    """The person signs in: the mock consents and redirects to the tool's loopback address."""
    httpx.get(url, follow_redirects=True, timeout=10)


def seeder(world: Path, mock: MockServer, files: dict[str, Path], **kwargs: Any) -> Seeder:
    options: dict[str, Any] = {
        "client_file": files["client"],
        "allow_list": files["allow"],
        "state_dir": files["state"],
        "endpoints": Endpoints.at(mock.base_url),
        "open_url": consent,
        "env": {},
        "dotenv": None,
    }
    return open_seeder(world, kwargs.pop("account", ACCOUNT), **(options | kwargs))


def writes(mock: MockServer) -> list[tuple[str, str]]:
    return [(m, p) for m, p in mock.state.requests if m != "GET" and p != "/token"]


def test_the_plan_lists_what_one_account_cannot_reproduce(world: Path) -> None:
    plan = make_plan(world)
    assert plan.world_id == "dev-02" and len(plan.files) == 14
    assert {label["name"] for label in plan.labels} == {"Autonoetic", "Newsletters"}
    notes = " ".join(plan.limitations)
    assert "10 MB" in notes and "unshare" in notes and "invalidate_history" in notes


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ("unlisted", "not in the seeding allow-list"),
        ("other_world", "not allowed to receive dev-02"),
        ("no_allow_list", "no allow-list"),
        ("no_client", "no OAuth client file"),
        ("product_client", "the product's OAuth client"),
        ("dotenv_client", "the product's OAuth client"),
        ("same_project", "in the product's Google Cloud project"),
        ("not_desktop", "Desktop-app client"),
        ("remote_api", "must be a local mock"),
    ],
)
def test_guards_refuse_before_anything_is_sent(
    world: Path,
    mock: MockServer,
    files: dict[str, Path],
    tmp_path: Path,
    change: str,
    expected: str,
) -> None:
    kwargs: dict[str, Any] = {}
    if change == "unlisted":
        kwargs["account"] = "someone.real@example.com"
    elif change == "other_world":
        kwargs["account"] = "other@example.com"
    elif change == "no_allow_list":
        kwargs["allow_list"] = tmp_path / "missing.txt"
    elif change == "no_client":
        kwargs["client_file"] = tmp_path / "missing.json"
    elif change == "product_client":
        kwargs["env"] = {"AUTONOETIC_GOOGLE_CLIENT_ID": CLIENT_ID}
    elif change == "dotenv_client":
        dotenv = tmp_path / ".env"
        dotenv.write_text(f'AUTONOETIC_GOOGLE_CLIENT_ID="{CLIENT_ID}"\n', encoding="utf-8")
        kwargs["dotenv"] = dotenv
    elif change == "same_project":
        data = json.loads(files["client"].read_text("utf-8"))
        data["installed"]["client_id"] = "123456789012-seeding.apps.googleusercontent.com"
        files["client"].write_text(json.dumps(data), "utf-8")
        kwargs["env"] = {
            "AUTONOETIC_GOOGLE_CLIENT_ID": "123456789012-product.apps.googleusercontent.com"
        }
    elif change == "not_desktop":
        files["client"].write_text(json.dumps({"web": {"client_id": CLIENT_ID}}), "utf-8")
    with pytest.raises(SeedingRefusedError, match=expected):
        if change == "remote_api":
            Endpoints.at("https://gmail.googleapis.com")
        else:
            seeder(world, mock, files, **kwargs)
    assert mock.state.requests == []  # not even the sign-in page was asked for


def test_only_a_verified_synthetic_package_is_seeded(
    world: Path, mock: MockServer, files: dict[str, Path], tmp_path: Path
) -> None:
    tampered = tmp_path / "dev-02"
    shutil.copytree(world, tampered)
    eml = next((tampered / "gmail" / "eml").glob("*.eml"))
    eml.write_bytes(eml.read_bytes() + b"\r\nadded by hand\r\n")
    with pytest.raises(SeedingRefusedError, match="does not match its manifest"):
        seeder(tampered, mock, files)
    locked = tmp_path / "locked" / "dev-02"
    shutil.copytree(world, locked)
    path = locked / "spec" / "world.yaml"
    path.write_text(
        path.read_text("utf-8").replace("partition: development", "partition: locked_test"),
        "utf-8",
    )
    with pytest.raises(SeedingRefusedError, match="locked_test"):
        seeder(locked, mock, files)
    assert mock.state.requests == []


def test_a_different_signed_in_account_gets_nothing(
    world: Path, mock: MockServer, files: dict[str, Path]
) -> None:
    mock.state.gmail.address = mock.state.drive.account = "personal.account@example.com"
    tool = seeder(world, mock, files)  # the person signed in with another account
    with pytest.raises(SeedingRefusedError, match="nothing was written"):
        tool.seed()
    assert writes(mock) == []
    granted = next(iter(mock.state.token_scopes.values())).split()
    assert sorted(granted) == sorted(SEEDING_SCOPES)


def test_seed_and_advance_load_the_world(
    world: Path, mock: MockServer, files: dict[str, Path]
) -> None:
    tool = seeder(world, mock, files)
    counts = tool.seed()
    gmail, drive = mock.state.gmail, mock.state.drive
    initial = {
        p.stem: json.loads(p.read_text("utf-8"))
        for p in (world / "gmail" / "messages").glob("*.json")
    }
    assert counts == {"labels": 2, "messages": len(initial), "files": 14}
    assert {label["name"] for label in gmail.labels} == {"Autonoetic", "Newsletters"}

    # Seeding again (or resuming) writes nothing new.
    before = len(writes(mock))
    assert seeder(world, mock, files).seed() == counts
    assert len(writes(mock)) == before

    end = max(
        datetime.fromisoformat(s["at"])
        for s in jsonl(world / "gmail" / "history.jsonl") + jsonl(world / "drive" / "changes.jsonl")
    )
    applied = tool.advance(end)
    assert applied == len(jsonl(world / "gmail" / "history.jsonl")) + len(
        jsonl(world / "drive" / "changes.jsonl")
    )
    assert tool.advance(end) == 0

    # Every message reads the same as the world's own resource, with its labels mapped.
    world_messages = dict(initial)
    for step in jsonl(world / "gmail" / "history.jsonl"):
        if step["gmail"]["op"] == "add":
            world_messages[step["gmail"]["message"]["id"]] = step["gmail"]["message"]
    assert len(gmail.messages) == len(world_messages)
    labels = {
        label["id"]: label["name"]
        for label in json.loads((world / "gmail" / "labels.json").read_text("utf-8"))["labels"]
    }
    real_label = {label["name"]: label["id"] for label in gmail.labels}
    threads: dict[str, set[str]] = {}
    for world_id, resource in world_messages.items():
        seeded = gmail.messages[tool.state["messages"][world_id]]
        assert from_gmail(seeded).body == from_gmail(resource).body
        assert seeded["internalDate"] == resource["internalDate"]
        threads.setdefault(resource["threadId"], set()).add(seeded["threadId"])
        name = {labels[i] for i in resource["labelIds"] if i.startswith("Label_")}
        if name and world_id not in {
            s["gmail"].get("message_id") for s in jsonl(world / "gmail" / "history.jsonl")
        }:
            assert {real_label[n] for n in name} <= set(seeded["labelIds"])
    assert all(len(ids) == 1 for ids in threads.values())  # the world's threads hold together

    # The timeline's label changes and deletion happened in the account.
    selected = real_label["Autonoetic"]
    for step in jsonl(world / "gmail" / "history.jsonl"):
        change = step["gmail"]
        if change["op"] in ("label_add", "label_remove", "delete"):
            seeded = gmail.messages[tool.state["messages"][change["message_id"]]]
            if change["op"] == "delete":
                assert "TRASH" in seeded["labelIds"]
            elif change["op"] == "label_add":
                assert selected in seeded["labelIds"]
    removed = [
        s["gmail"]["message_id"]
        for s in jsonl(world / "gmail" / "history.jsonl")
        if s["gmail"]["op"] == "label_remove"
    ]
    assert removed and all(
        selected not in gmail.messages[tool.state["messages"][m]]["labelIds"] for m in removed
    )

    # Drive: every file, its last version's content, the trash and the restore.
    index = {f["file_id"]: f for f in jsonl(world / "mvp2" / "drive_files.jsonl")}
    trashed = {
        s["drive"]["file_id"]: s["drive"]["op"]
        for s in jsonl(world / "drive" / "changes.jsonl")
        if s["drive"]["op"] in ("trash", "restore")
    }
    for world_id, row in index.items():
        real = tool.state["files"][world_id]
        resource = drive.files[real]
        assert resource["name"] == row["name"] and resource["mimeType"] == row["mimeType"]
        last = (world / row["versions"][-1]["content"]).read_bytes()
        formats = drive.content[real][drive.current[real]]
        assert next(iter(formats.values())) == last
        assert resource["trashed"] is (trashed.get(world_id) == "trash")
    assert set(trashed.values()) == {"trash", "restore"}


def test_the_command_line_plans_without_signing_in(
    world: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["plan", str(world)]) == 0
    out = capsys.readouterr().out
    assert "dev-02:" in out and "not reproduced" in out
    assert main(["seed", str(world)]) == 2  # no account: refused
    assert "refused" in capsys.readouterr().err


def test_imported_raw_is_the_world_eml(
    world: Path, mock: MockServer, files: dict[str, Path]
) -> None:
    """What the tool sends is the world's .eml file, byte for byte (nothing else is read)."""
    sent: list[bytes] = []
    tool = seeder(world, mock, files)
    original = tool.http.call

    def spy(method: str, url: str, payload: Any = None, **kw: Any) -> dict[str, Any]:
        if url.split("?")[0].endswith("/messages/import"):
            sent.append(base64.urlsafe_b64decode(payload["raw"] + "=="))
        return original(method, url, payload, **kw)

    tool.http.call = spy  # type: ignore[method-assign]
    tool.seed()
    emls = {p.read_bytes() for p in (world / "gmail" / "eml").glob("*.eml")}
    assert sent and set(sent) <= emls
