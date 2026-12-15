"""The scripted brief model: a deterministic stand-in for the ``brief`` route.

It reads the slots the prompt carries and writes what a model would: the meeting's purpose,
talking points and a short narrative, each citing the evidence IDs of the slot items it was made
from. Tests, the model-free evaluation and local runs without a model use it (it is a
``StubAdapter`` responder); E21 with the real model runs the same pipeline on the real route.

``ScriptedBriefModel(behaviour=...)`` also plays the failures the pipeline must survive:
``"invent"`` cites an evidence ID the slots don't have (grounding retries, then keeps only the
structured sections), ``"summary"`` adds a participant with a role the evidence doesn't give (a
person summary: refused the same way) and ``"broken"`` returns text that isn't JSON (the
template is used).

It answers both prompt families R8 can call (AUTONOETIC_BRIEF_PROMPT_VERSION): R8's own
``meeting-brief`` v1 (the slots as JSON, a ``MeetingBriefDraft``) and the brief prompts v1/v2
(the evidence pack, a ``BriefAnswer`` citing the pack's refs, :func:`answer_pack`). With the
brief prompts ``"invent"`` cites a ref the pack doesn't have and ``"summary"`` gives an attendee
a role the evidence doesn't (R8 never takes participants from that answer).
"""

import json
import re
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from autonoetic.llm_gateway import Message

_SLOTS = re.compile(r"<slots>\n(.*)\n</slots>", re.S)
INVENTED = UUID("00000000-0000-4000-8000-00000000dead")


class ScriptedBriefModel:
    def __init__(self, behaviour: str = "grounded") -> None:
        self.behaviour = behaviour
        self.calls = 0

    def __call__(self, model: str, messages: Sequence[Message], schema: Any) -> str | None:
        found = next((f for m in messages if (f := _SLOTS.search(m.content))), None)
        if found is None:
            pack = next((f for m in messages if (f := _PACK.search(m.content))), None)
            return None if pack is None else self._answer(pack.group(1))  # else not a brief
        self.calls += 1
        if self.behaviour == "broken":
            return "I cannot answer that in JSON."
        slots: dict[str, Any] = json.loads(found.group(1))
        draft = write(slots)
        if self.behaviour == "invent":
            draft["talking_points"].append(
                {"text": "Discuss the budget overrun", "evidence_ids": [str(INVENTED)]}
            )
        elif self.behaviour == "summary" and slots.get("participants"):
            person = dict(slots["participants"][0])
            person["role_context"] = "reliable, usually late with reports"
            draft["participants"] = [person]
        return json.dumps(draft)

    def _answer(self, pack: str) -> str:
        self.calls += 1
        if self.behaviour == "broken":
            return "I cannot answer that in JSON."
        answer = answer_pack(pack)
        if self.behaviour == "invent":
            answer["talking_points"].append(
                {"text": "Discuss the budget overrun", "refs": [INVENTED_REF]}
            )
        elif self.behaviour == "summary" and "\n  P1 " in pack:
            answer["participants"] = [
                {"person": "P1", "role": "reliable, usually late with reports"}
            ]
        return json.dumps(answer)


def write(slots: dict[str, Any]) -> dict[str, Any]:
    """Purpose, talking points and narrative from the slot items, citing their evidence."""
    out: dict[str, Any] = {"talking_points": []}
    purpose = slots.get("meeting_purpose")
    state = slots.get("project_state")
    if purpose:
        about = f" Current state: {state['summary']}." if state else ""
        out["meeting_purpose"] = {
            "text": f"Prepare for {purpose['text']}.{about}"[:1000],
            "evidence_ids": purpose["evidence_ids"] + (state["evidence_ids"] if state else []),
        }
    points: list[dict[str, Any]] = []

    def point(text: str, evidence: list[str]) -> None:
        points.append({"text": text, "evidence_ids": evidence})

    for change in slots.get("changes_since_last", []):
        point(f"Confirm: {change['description']}", change["evidence_ids"])
    for question in slots.get("questions", []):
        if question.get("evidence_ids"):
            point(f"Ask: {question['text']}", question["evidence_ids"])
    for item in slots.get("commitments", []):
        point(f"Follow up: {item['action']}", item["evidence_ids"])
    for deadline in slots.get("deadlines", []):
        point(f"Plan for the {deadline['subject']} ({deadline['due']})", deadline["evidence_ids"])
    out["talking_points"] = [{**p, "text": p["text"][:1000]} for p in points[:6]]
    cited: list[str] = []
    parts: list[str] = []
    if slots.get("changes_since_last"):
        n = len(slots["changes_since_last"])
        parts.append(f"{n} change{'s' if n != 1 else ''} since the last meeting")
        cited += [e for c in slots["changes_since_last"] for e in c["evidence_ids"]]
    if slots.get("commitments"):
        n = len(slots["commitments"])
        parts.append(f"{n} open commitment{'s' if n != 1 else ''}")
        cited += [e for c in slots["commitments"] for e in c["evidence_ids"]]
    conflicts = [q for q in slots.get("questions", []) if q.get("reason") == "conflict"]
    if conflicts:
        parts.append(f"{len(conflicts)} unresolved conflict{'s' if len(conflicts) != 1 else ''}")
        cited += [e for q in conflicts for e in q["evidence_ids"]]
    if parts and cited:
        out["narrative"] = {
            "text": ("There are " + ", ".join(parts) + ".")[:1000],
            "evidence_ids": list(dict.fromkeys(cited))[:50],
        }
    return out


# --- the brief prompts (``brief`` v1 and v2, briefs.prompt) -----------------------------------

_PACK = re.compile(r"<brief-input>\n(.*)\n</brief-input>", re.S)
_LINE = re.compile(r"^  (?P<ref>[EP]\d+) (?P<rest>.*)$")
_VALUE = re.compile(r"^    (?P<ref>E\d+) ")
INVENTED_REF = "E999"
_CHANGED = re.compile(r"^.*? / (?P<what>.*?): .* -> (?P<after>.*?) \(from ")
_TAG = re.compile(r"^\[[^\]]*\] ")


def _sections(pack: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current = ""
    for line in pack.splitlines():
        if line and not line.startswith(" ") and line.endswith(":"):
            current = line[:-1]
            found[current] = []
        elif current:
            found[current].append(line)
    return found


def answer_pack(pack: str) -> dict[str, Any]:
    """A ``BriefAnswer`` from the rendered pack: the purpose, talking points and a narrative,
    each citing the refs of the pack items it was made from (as :func:`write` does for R8's
    prompt)."""
    parts = _sections(pack)
    meeting = _LINE.match(parts.get("Meeting", [""])[0])
    out: dict[str, Any] = {"talking_points": []}
    if meeting:
        title = meeting["rest"].split(",")[0]
        out["meeting_purpose"] = {"text": f"Prepare for {title}.", "refs": [meeting["ref"]]}
    points: list[dict[str, Any]] = []
    cited: list[str] = []
    counts: dict[str, int] = {}
    for line in parts.get("Changes", []):
        if (found := _LINE.match(line)) and (change := _CHANGED.match(found["rest"])):
            text = f"Confirm: {change['what']} is now {change['after']}"
            points.append({"text": text, "refs": [found["ref"]]})
            cited.append(found["ref"])
            counts["changes"] = counts.get("changes", 0) + 1
    for line in parts.get("Commitments", []):
        if found := _LINE.match(line):
            action = _TAG.sub("", found["rest"].split(" (from ")[0])
            points.append({"text": f"Follow up: {action}", "refs": [found["ref"]]})
            cited.append(found["ref"])
            counts["open commitments"] = counts.get("open commitments", 0) + 1
    groups: list[list[str]] = []
    for line in parts.get("Conflicts", []):
        if found := _VALUE.match(line):
            if groups:
                groups[-1].append(found["ref"])
        else:
            groups.append([])  # a conflict's label line
    for refs in (g for g in groups if len(g) >= 2):
        points.append({"text": "Settle which value holds.", "refs": refs})
        cited += refs
        counts["conflicts"] = counts.get("conflicts", 0) + 1
    for line in parts.get("Facts", []):
        found = _LINE.match(line)
        if found and found["rest"].startswith("[current]") and "/ deadline:" in found["rest"]:
            what = found["rest"].removeprefix("[current] ").split(" (from ")[0]
            points.append({"text": f"Plan for {what}", "refs": [found["ref"]]})
    out["talking_points"] = [{**p, "text": p["text"][:600]} for p in points[:5]]
    said = [f"{n} {kind}" for kind, n in counts.items()]
    if said and cited:
        out["narrative"] = {
            "text": "There are " + " and ".join(said) + ".",
            "refs": list(dict.fromkeys(cited))[:20],
        }
    return out
