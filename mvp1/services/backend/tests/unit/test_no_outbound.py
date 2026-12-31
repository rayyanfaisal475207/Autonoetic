"""MVP2 7: commitments and conflict review have no outbound call path (REQ-4.19-05, SAFE).

Third parties are never contacted: "awaiting others" records the user's view only. This walks
every module the commitment and conflict-review code imports, transitively within
``autonoetic``, and checks that none of them can reach the network or another person: no HTTP,
socket or mail library, and none of the product's own modules that call out (connectors, the
model gateway, push channels). The integration tests run the same flows with every socket,
HTTP transport and SMTP client patched to fail (``test_commitments.py``).
"""

import ast
from pathlib import Path

import autonoetic

PACKAGE = Path(autonoetic.__file__).parent

ROOTS = (
    "autonoetic.commitments",
    "autonoetic.commitments.owner",
    "autonoetic.commitments.views",
    "autonoetic.commitments.actions",
    "autonoetic.conflicts",
    "autonoetic.conflicts.cards",
    "autonoetic.conflicts.resolve",
    "autonoetic.memory.commitments",
)
# Libraries that open connections or send mail.
NETWORK = {
    "aiohttp",
    "ftplib",
    "google",
    "googleapiclient",
    "grpc",
    "http",
    "httpx",
    "imaplib",
    "poplib",
    "redis",
    "requests",
    "smtplib",
    "socket",
    "ssl",
    "urllib",
    "urllib3",
    "websockets",
}
# The product's own modules that call out to providers, models or devices.
CALLS_OUT = (
    "autonoetic.connectors",
    # Calendar sync and its requests; reading occurrences (calendar.occurrences) and the
    # event fields (calendar.normalize) stay local.
    "autonoetic.calendar.service",
    "autonoetic.calendar.schedule",
    "autonoetic.calendar.sink",
    "autonoetic.drive",
    "autonoetic.email.digest",
    "autonoetic.gmail",
    "autonoetic.push",
    "autonoetic.llm_gateway.gateway",
    "autonoetic.llm_gateway.adapters",
    "autonoetic.workers",
)


def _path(module: str) -> Path | None:
    parts = module.split(".")[1:]
    base = PACKAGE.joinpath(*parts) if parts else PACKAGE
    if (base / "__init__.py").exists():
        return base / "__init__.py"
    if base.with_suffix(".py").exists():
        return base.with_suffix(".py")
    return None


def _imports(module: str) -> set[str]:
    path = _path(module)
    if path is None:
        return set()
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{module}: relative imports hide the import graph"
            assert node.module is not None
            found.add(node.module)
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def closure() -> tuple[set[str], set[str]]:
    """(autonoetic modules reached, top-level external packages imported)."""
    seen: set[str] = set()
    external: set[str] = set()
    stack = list(ROOTS)
    while stack:
        module = stack.pop()
        if module in seen:
            continue
        seen.add(module)
        for name in _imports(module):
            if name == "autonoetic" or name.startswith("autonoetic."):
                target = name if _path(name) else name.rsplit(".", 1)[0]
                if _path(target):
                    stack.append(target)
            else:
                external.add(name.split(".")[0])
    return {m for m in seen if _path(m)}, external


def test_the_roots_exist() -> None:
    for root in ROOTS:
        assert _path(root) is not None, root


def test_no_network_or_mail_library_is_reachable() -> None:
    modules, external = closure()
    assert "autonoetic.commitments.actions" in modules  # the walk really ran
    assert "autonoetic.world_state.transitions" in modules  # ...through to the world state
    assert not external & NETWORK, sorted(external & NETWORK)


def test_no_module_that_calls_out_is_reachable() -> None:
    modules, _ = closure()
    reached = sorted(m for m in modules if m.startswith(CALLS_OUT))
    assert reached == []
