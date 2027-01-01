"""SEC-11: the user-visible audit actions are real ones, labelled, and never security records."""

import re
from pathlib import Path

from autonoetic.api.routes_audit import AuditEventOut
from autonoetic.policy.audit_events import SECURITY_ONLY, USER_VISIBLE

PACKAGE = Path(__file__).resolve().parents[2] / "autonoetic"
# Actions written with an f-string: the prefix, and the module that writes the suffixes.
DYNAMIC = {
    "observation.": PACKAGE / "behaviour" / "service.py",
    "sync_failures.": PACKAGE / "connectors" / "sdk" / "failures.py",
}


def _source() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in PACKAGE.rglob("*.py"))


def test_every_listed_action_is_one_the_code_writes() -> None:
    source = _source()
    for action in USER_VISIBLE:
        if f'"{action}"' in source:
            continue
        prefix = next((p for p in DYNAMIC if action.startswith(p)), None)
        assert prefix is not None, f"{action} is never written"
        module = DYNAMIC[prefix].read_text(encoding="utf-8")
        suffix = action.removeprefix(prefix)
        # A suffix passed as a literal, or a resolution value named in the module.
        assert re.search(rf'"{re.escape(suffix)}"', module), action


def test_security_records_are_never_listed() -> None:
    assert SECURITY_ONLY.isdisjoint(USER_VISIBLE)
    source = _source()
    for action in SECURITY_ONLY:
        assert f'"{action}"' in source, f"{action} is not an action the code writes"


def test_every_label_is_plain_language() -> None:
    for action, label in USER_VISIBLE.items():
        assert label and label[0].isupper() and not label.endswith("."), action
        assert "_" not in label and "." not in label, action


def test_an_event_carries_no_details_or_client_hash() -> None:
    assert set(AuditEventOut.model_fields) == {
        "id",
        "action",
        "label",
        "actor",
        "target_type",
        "target_id",
        "at",
    }
