"""The MVP 1 demonstration (mvp1/README.md, main plan "MVP demonstration"), as a deterministic
script through the real API and workers:

1. a synthetic student uploads a course syllabus;
2. uploads a new version in which the midterm date changed;
3. asks for the date and gets the current answer with a citation to the exact span;
4. inspects the superseded value, and asks for the original date;
5. corrects another fact (the exam hall) and sees a user-confirmed version with history kept;
6. deletes the document: deletion is verified with zero residue, answers that cited it are
   redacted, the evidence is gone and the question now abstains.

The extraction and answer models are **scripted** (``scripted_models``): they follow the
prompts' rules mechanically, so the run is identical every time and tests the system, not a
model. ``--model gateway`` uses the configured gateway instead (F8's models, when selected).

    uv run --package autonoetic-eval python -m autonoetic_eval.demonstration \\
        --out docs/evidence/mvp1-9-demonstration.md
"""

import argparse
import json
import re
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from autonoetic.clock import SimulatedClock
from autonoetic.config import Settings, get_settings
from autonoetic.db.engine import make_engine
from autonoetic.llm_gateway import DEFAULT_ROUTES, LlmGateway, Message, build_gateway
from autonoetic.llm_gateway.adapters.stub import StubAdapter
from autonoetic.projection.embeddings import HashingEmbedder, embedder_from
from autonoetic.projection.vector_store import ChromaVectorStore
from autonoetic_mock_providers import MockServer, MockState
from fastapi.testclient import TestClient

from autonoetic_eval.harness.stack import Engines, Stack

EMAIL = "sara.ahmed+demonstration@example.edu"
PASSWORD = "demonstration-Passphrase-2026!"  # noqa: S105 - a synthetic user's password
TIMEZONE = "Asia/Karachi"

SYLLABUS_V1 = (
    "CS-401 Machine Learning: Course Outline (Spring 2026)\n\n"
    "Instructor: Dr. Ayesha Malik.\n\n"
    "The midterm exam is on Saturday 14 March 2026, 09:00 in Hall B.\n\n"
    "Assignments are due every second Friday."
)
SYLLABUS_V2 = SYLLABUS_V1.replace("Saturday 14 March 2026", "Saturday 21 March 2026")
FILE_NAME = "CS-401 course outline.txt"

DAYS = "Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday"
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
DATE = re.compile(rf"(?:{DAYS}) \d{{1,2}} (?:{MONTHS}) \d{{4}}(?:, \d{{2}}:\d{{2}})?")
HALL = re.compile(r"\bHall [A-Z]\b")
MIDTERM = re.compile(rf"The midterm exam is on (?P<date>{DATE.pattern}) in (?P<hall>Hall [A-Z])\.")
BLOCK = re.compile(r"\[(E\d+)\]([^\n]*)\n(.*?)(?=\n\n\[E\d+\]|\Z)", re.S)
# Ways a real model says an earlier value is not the current one (the scripted model says
# "no longer current"); the check is that it says so, not which words it uses.
NOT_CURRENT = re.compile(
    r"no longer (current|valid|applies)|superseded|(was|has been) (changed|updated|moved|"
    r"replaced|rescheduled)|now (on|scheduled)|updated date|new date|current date",
    re.I,
)
PAST = re.compile(r"\b(originally|before|used to|first planned|was it)\b", re.I)


# --- scripted models ------------------------------------------------------------------------


def _extraction(document: str) -> dict[str, Any]:
    match = MIDTERM.search(document)
    if match is None or "CS-401" not in document:
        return {"document_kind": "personal"}
    sentence = match.group(0)
    when = datetime.strptime(match.group("date"), "%A %d %B %Y, %H:%M")  # noqa: DTZ007 - a local wall time
    return {
        "document_kind": "official",
        "entities": [
            {
                "ref": "e1",
                "name": "CS-401",
                "type": "project",
                "chunk": "C1",
                "quote": "CS-401 Machine Learning",
            },
        ],  # fmt: skip
        "claims": [
            {
                "subject": "e1",
                "predicate": "event_time",
                "chunk": "C1",
                "quote": sentence,
                "confidence": 0.95,
                "qualifier": "midterm",
                "date_text": match.group("date"),
                "date_iso": when.strftime("%Y-%m-%dT%H:%M"),
            },
            {
                "subject": "e1",
                "predicate": "event_location",
                "chunk": "C1",
                "quote": sentence,
                "confidence": 0.9,
                "qualifier": "midterm",
                "value": match.group("hall"),
            },
        ],  # fmt: skip
        "commitments": [],
        "goals": [],
    }


def _answer(messages: Sequence[Message]) -> dict[str, Any]:
    """Follows the answer prompt's rules: use only the evidence, prefer current items, use
    superseded ones only for a question about the past, quote values exactly, cite labels."""
    user = next(m.content for m in messages if m.role == "user")
    question = user.split("\n", 1)[0].removeprefix("Question: ")
    evidence = user.split("<evidence>\n", 1)[1].rsplit("\n</evidence>", 1)[0]
    past = bool(PAST.search(question))
    pattern = HALL if question.lower().startswith("where") else DATE
    items = [(m.group(1), m.group(2), m.group(3)) for m in BLOCK.finditer(evidence)]

    def rank(item: tuple[str, str, str]) -> tuple[int, int]:
        superseded = "superseded" in item[1]
        mine = "Your correction" in item[1] or "confirmed by you" in item[1]
        return (0 if superseded == past else 1, 0 if mine else 1)

    for label, header, body in sorted(items, key=rank):
        if past != ("superseded" in header):
            continue
        found = pattern.search(body)
        if found:
            what = "held in" if pattern is HALL else "on"
            text = f"The CS-401 midterm is {what} {found.group(0)}."
            if past:
                text = (
                    f"The CS-401 midterm was originally on {found.group(0)};"
                    " that is no longer current."
                )
            return {"abstain": False, "claims": [{"text": text, "evidence": [label]}]}
    return {"abstain": True, "abstain_reason": "not_stated"}


def scripted_models(model: str, messages: Sequence[Message], schema: Any) -> str | None:
    if any(m.content.startswith("You answer a user's question") for m in messages):
        return json.dumps(_answer(messages))
    # Everything else is extraction: judges only run on a real model (MVP1 6).
    return json.dumps(_extraction("\n".join(m.content for m in messages)))


# --- the script -----------------------------------------------------------------------------


@dataclass
class Step:
    number: int
    title: str
    did: str
    saw: list[str] = field(default_factory=list)
    checks: list[tuple[str, bool]] = field(default_factory=list)

    def check(self, name: str, ok: bool) -> bool:
        self.checks.append((name, ok))
        return ok

    @property
    def passed(self) -> bool:
        return all(ok for _, ok in self.checks)


def _events(body: str) -> list[tuple[str, dict[str, Any]]]:
    out = []
    for block in body.strip().split("\n\n"):
        if block.startswith("event: "):
            name, data = block.split("\n", 1)
            out.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return out


class Demonstration:
    def __init__(self, stack: Stack) -> None:
        self.stack = stack
        self.client: TestClient = stack.client()
        self.steps: list[Step] = []
        self.item_id = ""
        self.chat_id = ""

    def at(self, iso: str) -> None:
        """Move the simulated clock; sign in again if the session expired meanwhile, as a
        returning student would."""
        self.stack.move_to(datetime.fromisoformat(iso))
        if self.client.get("/api/v1/me").status_code == 401:
            self.client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})

    def step(self, title: str, did: str) -> Step:
        s = Step(len(self.steps) + 1, title, did)
        self.steps.append(s)
        return s

    def ask(self, question: str) -> dict[str, Any]:
        response = self.client.post(
            f"/api/v1/chat/sessions/{self.chat_id}/messages", json={"content": question}
        )
        events = _events(response.text)
        messages = self.client.get(f"/api/v1/chat/sessions/{self.chat_id}/messages").json()
        detail: dict[str, Any] = self.client.get(
            f"/api/v1/chat/messages/{messages[-1]['id']}"
        ).json()
        detail["events"] = [name for name, _ in events]
        return detail

    def midterm_fact(self, predicate: str) -> dict[str, Any] | None:
        listing = self.client.get("/api/v1/memory/facts")
        if listing.status_code != 200:
            raise RuntimeError(f"memory listing failed: {listing.status_code} {listing.text}")
        for fact in listing.json():
            if fact["predicate"] == predicate and fact["qualifier"] == "midterm":
                detail: dict[str, Any] = self.client.get(
                    f"/api/v1/memory/facts/{fact['id']}"
                ).json()
                return detail
        return None

    def run(self) -> list[Step]:
        c = self.client
        self.at("2026-01-05T09:00:00+00:00")
        s = self.step("Sign up", "Register a synthetic student and accept the product terms.")
        registered = c.post(
            "/api/v1/auth/register",
            json={"email": EMAIL, "password": PASSWORD, "display_name": "Sara Ahmed",
                  "timezone": TIMEZONE, "accept_product_consent": True,
                  "product_consent_version": "1.0",
                  "product_consent_text": "Autonoetic product terms v1.0 (demonstration)",
                  "data_class": "synthetic"},
        )  # fmt: skip
        s.check("account created", registered.status_code == 201)
        s.check(
            "signed in",
            c.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}).status_code
            == 204,
        )
        s.check("synthetic account", c.get("/api/v1/me").json()["data_class"] == "synthetic")

        self.at("2026-01-06T05:00:00+00:00")
        s = self.step("Upload the syllabus", f"Upload “{FILE_NAME}” (midterm 14 March).")
        up = c.post(
            "/api/v1/documents", files={"file": (FILE_NAME, SYLLABUS_V1.encode(), "text/plain")}
        )
        s.check("upload accepted", up.status_code == 201)
        self.item_id = str(up.json().get("item_id", ""))
        self.stack.drain()
        doc = c.get(f"/api/v1/documents/{self.item_id}").json()
        s.saw.append(f"Processing: {doc.get('status')} · versions {len(doc.get('versions', []))}")
        fact = self.midterm_fact("event_time")
        current = [v for v in (fact or {}).get("versions", []) if v["claim_status"] == "current"]
        s.saw.append(f"Memory: midterm time = {current[0]['value_display'] if current else '–'}")
        s.check("midterm time learned", bool(current) and "14 March" in current[0]["value_display"])

        self.at("2026-02-01T05:00:00+00:00")
        s = self.step(
            "Upload the new version", "Replace it with version 2 (midterm moved to 21 March)."
        )
        rep = c.post(
            f"/api/v1/documents/{self.item_id}/versions",
            files={"file": (FILE_NAME, SYLLABUS_V2.encode(), "text/plain")},
        )
        s.check("new version accepted", rep.status_code == 201)
        self.stack.drain()
        fact = self.midterm_fact("event_time") or {}
        versions = fact.get("versions", [])
        for v in versions:
            s.saw.append(
                f"{v['claim_status']}: {v['value_display']} ({v['selection_reason_code']})"
            )
        old = [v for v in versions if "14 March" in v["value_display"]]
        new = [v for v in versions if "21 March" in v["value_display"]]
        s.check("21 March is current", bool(new) and new[0]["claim_status"] == "current")
        s.check(
            "14 March kept as superseded history",
            bool(old) and old[0]["claim_status"] == "superseded",
        )
        s.check(
            "superseded because the same source has a newer version",
            bool(new) and new[0]["selection_reason_code"] == "SAME_SOURCE_NEWER_VERSION",
        )

        self.at("2026-02-02T05:00:00+00:00")
        self.chat_id = str(c.post("/api/v1/chat/sessions", json={"title": "CS-401"}).json()["id"])
        s = self.step("Ask for the date", "Ask “When is the CS-401 midterm exam?”")
        answer = self.ask("When is the CS-401 midterm exam?")
        s.saw.append(f"Answer: {answer['content']}")
        s.check("answered from current evidence", answer["status"] == "answered")
        s.check("says 21 March", "21 March" in answer["content"])
        s.check("never says 14 March", "14 March" not in answer["content"])
        s.check("grounding passed", answer["grounding"] == "pass")
        s.check("has a citation", bool(answer["citations"]))
        if answer["citations"]:
            cite = answer["citations"][0]
            ev = c.get(f"/api/v1/evidence/{cite['evidence_kind']}/{cite['evidence_ref']}").json()
            spans = ev.get("spans", [])
            marked = [sp["text"][sp["highlight_start"] : sp["highlight_end"]] for sp in spans]
            shown = " ".join(marked[0].split()) if marked else "–"
            s.saw.append(f"Citation opens the {cite['evidence_kind']}, marked: “{shown}”")
            s.check(
                "the cited span is in the current version and states 21 March",
                bool(spans) and spans[0]["is_current_version"] and "21 March" in "".join(marked),
            )
        current_answer = answer["id"]

        s = self.step(
            "Inspect the superseded value", "Ask “What was the CS-401 midterm date originally?”"
        )
        history = self.ask("What was the CS-401 midterm date originally?")
        s.saw.append(f"Answer: {history['content']}")
        s.check("answered", history["status"] == "answered")
        said = history["content"]
        s.check(
            "says 14 March and that it is no longer current",
            "14 March" in said and bool(NOT_CURRENT.search(said)),
        )

        s = self.step("Correct another fact", "Correct the exam hall from Hall B to Hall C.")
        location = self.midterm_fact("event_location") or {}
        corrected = c.post(
            "/api/v1/feedback",
            json={
                "target_type": "fact",
                "target_id": location.get("id"),
                "feedback_type": "correct",
                "value": "Hall C",
                "note": "announced in class",
                "expected_row_version": location.get("row_version"),
            },
            headers={"Idempotency-Key": "demonstration-correct-hall"},
        )  # fmt: skip
        s.check("correction applied", corrected.status_code == 200
                and corrected.json()["handler_status"] == "applied")  # fmt: skip
        location = self.midterm_fact("event_location") or {}
        for v in location.get("versions", []):
            s.saw.append(f"{v['claim_status']}: {v['value_display']} ({v['verification']})")
        now = [v for v in location.get("versions", []) if v["claim_status"] == "current"]
        s.check("Hall C is current and user-confirmed",
                bool(now) and now[0]["value_display"] == "Hall C"
                and now[0]["verification"] == "user_confirmed")  # fmt: skip
        s.check("Hall B kept, not overwritten",
                any(v["value_display"] == "Hall B" and v["claim_status"] == "superseded"
                    for v in location.get("versions", [])))  # fmt: skip
        where = self.ask("Where is the CS-401 midterm held?")
        s.saw.append(f"Answer: {where['content']}")
        s.check("the answer uses the correction", "Hall C" in where["content"])

        self.at("2026-02-03T05:00:00+00:00")
        s = self.step("Delete the document", "Delete the syllabus and verify the deletion.")
        deleted = c.delete(f"/api/v1/documents/{self.item_id}")
        s.check("deletion accepted", deleted.status_code == 202)
        self.stack.drain()
        report = c.get(f"/api/v1/deletions/{deleted.json()['deletion_request_id']}").json()
        s.saw.append(f"Deletion: {report['status']} · residue {report.get('residue')}")
        if report["status"] != "completed":
            s.saw.append(f"Deletion report: {json.dumps(report)[:1500]}")
        s.check("deletion completed", report["status"] == "completed")
        s.check("zero residue in every store (E12)",
                sum(int(v) for v in report.get("residue", {}).values()) == 0)  # fmt: skip
        redacted = c.get(f"/api/v1/chat/messages/{current_answer}").json()
        s.check("the earlier answer citing it is redacted", redacted["status"] == "redacted")
        again = self.ask("When is the CS-401 midterm exam?")
        s.saw.append(f"Asked again: {again['status']} ({again['reason_code']})")
        s.check("the question now abstains", again["status"] == "abstained")
        s.check("the midterm time is no longer in memory", self.midterm_fact("event_time") is None)
        self.client.close()
        return self.steps


def transcript(steps: list[Step], *, models: str) -> str:
    lines = [
        "# MVP 1 demonstration — transcript",
        "",
        "Generated by `python -m autonoetic_eval.demonstration` against the real API and "
        f"workers. Models: {models}. A synthetic student; every time is simulated.",
        "",
    ]
    for s in steps:
        lines += [f"## {s.number}. {s.title} — {'passed' if s.passed else 'FAILED'}", "", s.did, ""]
        lines += [f"- {seen}" for seen in s.saw]
        lines += [f"- {'✓' if ok else '✗'} {name}" for name, ok in s.checks]
        lines.append("")
    total = sum(len(s.checks) for s in steps)
    passed = sum(ok for s in steps for _, ok in s.checks)
    lines.append(f"**{passed} of {total} checks passed.**")
    return "\n".join(lines) + "\n"


def make_stack(
    settings: Settings,
    root: Path,
    mock: MockServer,
    *,
    scripted: bool,
    engines: Engines | None = None,
    chroma_url: str | None = None,
) -> Stack:
    clock = SimulatedClock(datetime(2026, 1, 1, tzinfo=UTC))
    engines = engines or Engines(
        app=make_engine(settings.database_url),
        sync=make_engine(settings.sync_database_url),
        relay=make_engine(settings.relay_database_url),
    )
    gateway = (
        LlmGateway(
            adapters={"stub": StubAdapter(responder=scripted_models)},
            routes=DEFAULT_ROUTES,
            clock=clock,
        )
        if scripted
        else build_gateway(settings, clock=clock, engine=engines.app)
    )
    return Stack(
        engines=engines,
        objects_root=root,
        vectors=ChromaVectorStore(chroma_url or settings.chroma_url),
        embedder=HashingEmbedder() if scripted else embedder_from(settings),
        gateway=gateway,
        clock=clock,
        mock=mock,
    )


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr] # ✓ and – on Windows
    parser = argparse.ArgumentParser(prog="autonoetic-demonstration")
    parser.add_argument("--model", choices=["scripted", "gateway"], default="scripted")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument(
        "--throwaway", action="store_true", help="a disposable PostgreSQL and Chroma in Docker"
    )
    args = parser.parse_args(argv)
    settings = get_settings()
    scripted = args.model == "scripted"

    def run(engines: Engines | None, chroma_url: str | None) -> list[Step]:
        with tempfile.TemporaryDirectory() as root, MockServer(MockState()) as mock:
            stack = make_stack(
                settings,
                Path(root),
                mock,
                scripted=scripted,
                engines=engines,
                chroma_url=chroma_url,
            )
            try:
                return Demonstration(stack).run()
            finally:
                stack.close()

    if args.throwaway:
        from autonoetic_eval.baseline import throwaway_stack

        with throwaway_stack() as (engines, chroma_url):
            steps = run(engines, chroma_url)
    else:
        steps = run(None, None)
    text = transcript(
        steps, models="scripted extraction and answers" if scripted else "the configured gateway"
    )
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0 if all(s.passed for s in steps) else 1


if __name__ == "__main__":
    raise SystemExit(main())
