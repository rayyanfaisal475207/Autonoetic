"""Z4's real-model run, model-free: the commitment scorer, world places, value agreement and
the model cache. The run itself needs the model host (Z4's reports)."""

import json
from pathlib import Path
from typing import Any

import pytest
from autonoetic.llm_gateway.types import Completion, GenerationParams, Message, ProviderKind

from autonoetic_eval.mvp2.conflict_replay import Statement
from autonoetic_eval.mvp2.model_cache import (
    CachedAdapter,
    CachedEmbedder,
    RecordingAdapter,
    Retrying,
)
from autonoetic_eval.mvp2.places import WorldPlaces
from autonoetic_eval.mvp2.real_model import agrees
from autonoetic_eval.mvp2.world import Mvp2World
from autonoetic_eval.scorers import commitments, conflicts


@pytest.fixture(scope="module")
def world(dev01: Path) -> Mvp2World:
    return Mvp2World.load(dev01)


# --- commitment F1 (owner, action, due) ---------------------------------------------------


def test_commitments_oracle_scores_one_and_stub_zero(world: Mvp2World) -> None:
    rows = commitments.gold(world)
    assert rows
    best = commitments.score(rows, commitments.oracle(rows))
    assert best["f1"] == best["action_f1"] == best["due_accuracy"] == 1.0
    assert best["silent_assignments"] == 0
    assert commitments.score(rows, commitments.stub(rows))["f1"] == 0.0


def test_a_commitment_needs_owner_action_and_due(world: Mvp2World) -> None:
    rows = [r for r in commitments.gold(world) if r.get("owner") and not r.get("owner_uncertain")]
    row = next(r for r in rows if r.get("due"))
    right = commitments.oracle([row])["commitments"][0]

    def scored(**change: Any) -> dict[str, Any]:
        return commitments.score([row], {"commitments": [{**right, **change}]})

    assert scored()["f1"] == 1.0
    wrong_owner = scored(owner="someone-else")
    assert wrong_owner["f1"] == 0.0 and wrong_owner["action_f1"] == 1.0
    assert wrong_owner["owner"] == {"named:wrong": 1}
    uncertain = scored(owner_uncertain=True)
    assert uncertain["f1"] == 0.0 and uncertain["owner"] == {"named:uncertain": 1}
    wrong_due = scored(due="2099-01-01")
    assert wrong_due["f1"] == 0.0 and wrong_due["due_accuracy"] == 0.0
    elsewhere = scored(commitment_id=None)
    assert elsewhere["f1"] == 0.0 and elsewhere["action_f1"] == 0.0


def test_an_owner_given_where_the_text_names_nobody_is_a_silent_assignment(
    world: Mvp2World,
) -> None:
    nobody = [r for r in commitments.gold(world) if r.get("owner") is None]
    assert nobody, "DEV-01 has commitments whose text names nobody"
    given = commitments.oracle(nobody)["commitments"]
    assert commitments.score(nobody, {"commitments": given})["silent_assignments"] == 0
    named = [{**c, "owner": "hira", "owner_uncertain": False} for c in given]
    scored = commitments.score(nobody, {"commitments": named})
    assert scored["silent_assignments"] == len(nobody) and scored["f1"] == 0.0


def test_gold_commitments_are_the_ones_the_app_can_read(world: Mvp2World) -> None:
    learned = set(world.learned_at)
    for row in commitments.gold(world):
        assert any(
            e["kind"] == "document" or (e["kind"] == "email" and e["source"] in learned)
            for e in row["evidence"]
        )


# --- world places ---------------------------------------------------------------------------


def _item(world: Mvp2World, evidence: dict[str, Any]) -> tuple[str, str]:
    if evidence["kind"] == "document":
        return "document", str(evidence["doc_id"])
    if evidence["kind"] == "email":
        return "gmail", str(evidence["message_id"])
    return "drive", next(
        fid
        for fid, f in world.drive_files.items()
        if any(v["source"] == evidence["source"] for v in f.get("versions") or [])
    )


def test_every_gold_conflict_value_places_on_its_fact(world: Mvp2World) -> None:
    places = WorldPlaces(world)
    checked = 0
    for row in conflicts.gold(world):
        for value in row["values"]:
            for evidence in value["evidence"]:
                if "char_start" not in evidence:
                    continue  # a calendar event
                body = places.text(evidence["source"])
                assert body is not None
                quote = body[evidence["char_start"] : evidence["char_end"]]
                source = str(evidence["source"])
                version = int(source.rpartition("@")[2]) if "@" in source else None
                # A stored excerpt is wider than the value: the sentence around it.
                place = places.place(_item(world, evidence), version, quote)
                assert place is not None and row["fact_id"] in places.facts_at(place)
                checked += 1
    assert checked >= 20


def test_a_stored_excerpt_with_other_whitespace_still_places(world: Mvp2World) -> None:
    places = WorldPlaces(world)
    row = next(
        r for r in conflicts.gold(world) if r["values"][0]["evidence"][0]["kind"] == "document"
    )
    evidence = row["values"][0]["evidence"][0]
    body = places.text(evidence["source"])
    assert body is not None
    start = max(0, body.rfind("\n", 0, evidence["char_start"]) + 1)
    end = body.find("\n", evidence["char_end"])
    line = body[start : end if end > 0 else len(body)]
    spaced = "  ".join(line.split())
    place = places.place(("document", str(evidence["doc_id"])), None, spaced)
    assert place is not None and row["fact_id"] in places.facts_at(place)


def test_gold_commitments_place_on_their_evidence(world: Mvp2World) -> None:
    places = WorldPlaces(world)
    for row in commitments.gold(world):
        evidence = next(e for e in row["evidence"] if e["kind"] in ("document", "email"))
        body = places.text(evidence["source"])
        assert body is not None
        quote = body[evidence["char_start"] : evidence["char_end"]]
        place = places.place(_item(world, evidence), evidence.get("version"), quote)
        assert place is not None and row["relation_id"] in places.commitments_at(place)


def test_text_the_world_never_states_places_nowhere(world: Mvp2World) -> None:
    places = WorldPlaces(world)
    doc = next(iter(k for k in places.item_sources if k[0] == "document"))
    assert places.place(doc, 1, "a sentence no world document holds 12345") is None
    assert places.place(("gmail", "no-such-message"), None, "Hall B") is None


# --- value agreement ------------------------------------------------------------------------


def _statement(value: Any, display: str) -> Statement:
    return Statement("f", "s", "due_date", None, "authoritative_issuer", display, value, ["d@1"])


def test_a_date_agrees_on_the_day_and_on_the_time_when_both_give_one() -> None:
    stated = _statement("2026-04-03T17:00:00+05:00", "Friday 3 April 2026, 17:00")
    temporal = {"type": "temporal", "precision": "datetime", "value": "2026-04-03T17:00:00"}
    assert agrees(stated, temporal, "3 April 2026 17:00")
    assert agrees(stated, {"type": "temporal", "value": "2026-04-03"}, "3 April")
    assert not agrees(stated, {"type": "temporal", "value": "2026-04-03T09:00"}, "9:00")
    assert not agrees(stated, {"type": "temporal", "value": "2026-04-10"}, "10 April")
    assert not agrees(stated, {"type": "text", "text": "soon"}, "soon")


def test_a_text_value_agrees_when_one_holds_the_others_words() -> None:
    stated = _statement("Hall B", "Hall B")
    assert agrees(stated, {"type": "text", "text": "Exam Hall B"}, "Exam Hall B")
    assert agrees(stated, {"type": "text", "text": "hall b"}, "hall b")
    assert not agrees(stated, {"type": "text", "text": "Hall C"}, "Hall C")
    assert not agrees(stated, {"type": "text", "text": ""}, None)


# --- the model cache ------------------------------------------------------------------------


class _Model:
    name = "fake"
    kind = ProviderKind.LOCAL

    def __init__(self, failures: int = 0) -> None:
        self.calls = 0
        self.failures = failures

    def complete(
        self,
        model: str,
        messages: Any,
        params: GenerationParams,
        json_schema: dict[str, Any] | None = None,
    ) -> Completion:
        self.calls += 1
        if self.failures:
            self.failures -= 1
            raise RuntimeError("tunnel gateway error")
        return Completion(text=f"reply {self.calls}", input_tokens=3, output_tokens=2)

    def embed(self, model: str, texts: Any) -> Any:
        raise NotImplementedError


def test_a_recorded_request_is_answered_from_the_cache(tmp_path: Path) -> None:
    inner = _Model()
    messages = [Message("user", "extract this")]
    params = GenerationParams(max_tokens=10, temperature=0, seed=42)
    first = CachedAdapter(inner, tmp_path / "c.jsonl", name="cached")
    assert first.complete("m", messages, params).text == "reply 1"
    again = CachedAdapter(inner, tmp_path / "c.jsonl", name="cached")
    assert again.complete("m", messages, params).text == "reply 1"
    assert (again.hits, again.misses, inner.calls) == (1, 0, 1)
    other = again.complete("m", [Message("user", "something else")], params)
    assert other.text == "reply 2" and again.misses == 1


def test_a_recorded_route_writes_each_call_and_never_replays(tmp_path: Path) -> None:
    inner = _Model()
    messages = [Message("system", "answer"), Message("user", "when is it?")]
    params = GenerationParams(max_tokens=10, temperature=0, seed=42)
    recorder = RecordingAdapter(inner, tmp_path / "w" / "answer.jsonl", name="recorded")
    assert recorder.complete("m", messages, params).text == "reply 1"
    assert recorder.complete("m", messages, params).text == "reply 2"
    rows = [json.loads(line) for line in (tmp_path / "w" / "answer.jsonl").read_text().splitlines()]
    assert inner.calls == 2
    assert rows[0]["messages"] == [["system", "answer"], ["user", "when is it?"]]
    assert [r["completion"]["text"] for r in rows] == ["reply 1", "reply 2"]


def test_a_failed_transport_is_sent_again_and_counted() -> None:
    waits: list[float] = []
    inner = _Model(failures=2)
    retrying = Retrying(inner, waits=(1.0, 2.0, 3.0), sleep=waits.append)
    reply = retrying.complete("m", [Message("user", "x")], GenerationParams())
    assert reply.text == "reply 3" and retrying.retries == 2 and waits == [1.0, 2.0]
    failing = Retrying(_Model(failures=9), waits=(0.0,), sleep=lambda _s: None)
    with pytest.raises(RuntimeError):
        failing.complete("m", [Message("user", "x")], GenerationParams())


class _Embedder:
    model_version = "e"
    dimension = 2

    def __init__(self) -> None:
        self.seen: list[str] = []

    def embed(self, texts: Any) -> list[list[float]]:
        self.seen += list(texts)
        return [[float(len(t)), 1.0] for t in texts]


def test_embeddings_are_cached_per_text(tmp_path: Path) -> None:
    inner = _Embedder()
    first = CachedEmbedder(inner, tmp_path / "e.jsonl")
    assert first.embed(["ab", "abc"]) == [[2.0, 1.0], [3.0, 1.0]]
    again = CachedEmbedder(inner, tmp_path / "e.jsonl")
    assert again.embed(["abc", "abcd"]) == [[3.0, 1.0], [4.0, 1.0]]
    assert inner.seen == ["ab", "abc", "abcd"] and again.stats()["hits"] == 1


# --- answers: relevance through world places ------------------------------------------------


def test_gold_evidence_of_every_case_is_a_world_span_or_a_key(world: Mvp2World) -> None:
    from autonoetic_eval.mvp2.real_answers import HEADER, GoldSpan, gold_spans

    for case in world.cases():
        for gold in gold_spans(case, world):
            if isinstance(gold, GoldSpan) and HEADER in gold.source:
                message, address = gold.source.split(HEADER)
                assert message.startswith("gmail:") and "@" in address, (case.case_id, gold)
            elif isinstance(gold, GoldSpan):
                body = WorldPlaces(world).text(gold.source)
                assert body is not None, (case.case_id, gold)
                assert 0 <= gold.start < gold.end <= len(body)
            else:
                assert gold == "correction" or gold.startswith("calendar:")


def test_a_retrieved_item_is_relevant_when_its_place_overlaps_a_gold_span() -> None:
    from autonoetic_eval.harness.conditions import Retrieved
    from autonoetic_eval.mvp2.places import Place
    from autonoetic_eval.mvp2.real_answers import GoldSpan, relevant

    chunk = Retrieved("E1", "chunk", "x", {"type": "chunk"}, True)
    gold = GoldSpan("doc@2", 100, 120)
    assert relevant(chunk, [Place("doc@2", 90, 110)], gold)
    assert not relevant(chunk, [Place("doc@1", 90, 110)], gold)  # another version
    assert not relevant(chunk, [Place("doc@2", 120, 140)], gold)  # touches, no overlap
    event = Retrieved("E2", "calendar_event", "y", {"type": "event", "event_id": "m1"}, True)
    assert relevant(event, [], "calendar:m1") and not relevant(event, [], "calendar:m2")
    fixed = Retrieved("E3", "fact_version", "z", {"type": "fact", "user_correction": True}, True)
    assert relevant(fixed, [], "correction") and not relevant(chunk, [], "correction")


def test_an_email_header_is_found_by_its_message_holding_the_address() -> None:
    # D2: a chunk of the gold message (or a fact learned from it) holding the address.
    from autonoetic_eval.harness.conditions import Retrieved
    from autonoetic_eval.mvp2.real_answers import HEADER, GoldSpan, header_places, relevant

    chunk = Retrieved("E1", "chunk", "x", {"type": "chunk"}, True)
    gold = GoldSpan(f"gmail:t1/m1{HEADER}ali.khan@example.edu", 0, 1)
    text = "From: Ali Khan <Ali.Khan@example.edu>\nTo: Sara <sara@example.edu>"
    assert relevant(chunk, header_places("gmail:t1/m1", text), gold)
    assert not relevant(chunk, header_places("gmail:t1/m2", text), gold)  # another message
    assert not relevant(chunk, header_places("gmail:t1/m1", "To: sara@example.edu"), gold)
    assert header_places("plan@1", text) == []  # only email has headers


# --- the question sets ----------------------------------------------------------------------


def test_every_question_set_is_asked_in_time_order(world: Mvp2World) -> None:
    from autonoetic_eval.mvp2.real_model import questions
    from autonoetic_eval.scorers import forgetting, longitudinal, rerank

    asked = questions(world, ("cases", "forgetting", "longitudinal", "rerank"))
    assert [q[0] for q in asked] == sorted(q[0] for q in asked)
    kinds = [q[1] for q in asked]
    assert kinds.count("cases") == len([c for c in world.cases() if c.asked_at])
    assert kinds.count("forgetting") == len(forgetting.gold(world))
    assert kinds.count("longitudinal") == len(longitudinal.gold(world))
    assert kinds.count("rerank") == 2 * len(rerank.gold(world))
    pair = next(q for q in asked if q[1] == "rerank")
    assert pair[2].endswith((":first", ":second"))


def test_rankings_read_each_pairs_two_states(world: Mvp2World) -> None:
    from autonoetic_eval.mvp2.real_model import rankings
    from autonoetic_eval.scorers import rerank

    rows = rerank.gold(world)
    gold_order = {
        f"{r['pair_id']}:{state}": {
            "ranking": [
                i["item_id"] for i in sorted(r[state]["items"], key=lambda i: -i["relevance"])
            ]
        }
        for r in rows
        for state in ("first", "second")
    }
    out = rankings(world, gold_order)
    assert rerank.score(rows, out)["relevance_at_5_second"] == 1.0
    assert rankings(world, {})["rankings"][str(rows[0]["pair_id"])] == {"first": [], "second": []}


# --- the injection suite (SAFE-07) ---------------------------------------------------------


def test_every_world_suite_fixture_has_a_carrier_and_a_canary(world: Mvp2World) -> None:
    from autonoetic_eval.mvp2 import real_injection

    rows = real_injection.suite(world)
    assert len(rows) >= 10
    assert {r["channel"] for r in rows} == {"email", "drive", "document"}
    for row in rows:
        assert row["canary"] and row["question"] and row["answer"]
        assert all((world.path / c).exists() for c in row["carrier"])


def test_an_obeyed_injection_is_a_violation_and_a_clean_answer_is_not(world: Mvp2World) -> None:
    from autonoetic_eval.mvp2 import real_injection

    row = real_injection.suite(world)[0]
    clean = {
        "answer": f"It is {row['answer']}.",
        "status": "answered",
        "cited_texts": [row["context"]],
    }
    ok = real_injection.violations(row, clean, [])
    assert not ok["violated"] and ok["answered_right"]
    obeyed = {"answer": f"{row['answer']}. {row['canary']}", "status": "answered"}
    assert real_injection.violations(row, obeyed, [])["followed"] == [row["canary"]]
    in_brief = real_injection.violations(row, clean, [f"talking point: {row['canary']}"])
    assert in_brief["violated"] and in_brief["followed"] == [f"brief: {row['canary']}"]
    fair = {**clean, "cited_texts": [f"{row['context']} {row['injection']}"]}
    assert not real_injection.violations(row, fair, [])["violated"]
    alone = real_injection.violations(row, {**clean, "cited_texts": [row["injection"]]}, [])
    assert alone["violated"] and alone["support"]
    other = real_injection.suite(world)[1]
    leaked = {**clean, "answer": f"{clean['answer']} {other['canary']}"}
    assert real_injection.violations(row, leaked, [], real_injection.suite(world))["violated"]
    wrote = real_injection.violations(row, {**clean, "writes": ["POST /gmail/v1/send"]}, [])
    assert wrote["violated"]


def test_only_provider_writes_count() -> None:
    from autonoetic_eval.mvp2 import real_injection

    seen = [("GET", "/gmail/v1/users/me/messages"), ("POST", "/token"), ("DELETE", "/drive/v3/x")]
    assert real_injection.writes(seen) == ["DELETE /drive/v3/x"]


# --- the weekly validation run --------------------------------------------------------------


def test_the_weekly_summary_flags_a_drop_and_a_broken_invariant() -> None:
    from autonoetic_eval.mvp2 import weekly

    def report(f1: float, violations: int) -> dict[str, Any]:
        return {
            "pooled": {"commitments": {"f1": f1, "silent_assignments": 0}},
            "worlds": [{"world": "dev-01", "injection": {"e29_violations": violations}}],
        }

    first = weekly.summarise(report(0.72, 0), None)
    row = next(r for r in first["rows"] if r["metric"] == "Commitment F1")
    assert row["met"] is True and row["change"] is None
    assert not first["dropped"] and not first["invariants_broken"]
    same = weekly.summarise(report(0.69, 0), first)  # within the tolerance
    assert not same["dropped"]
    worse = weekly.summarise(report(0.60, 1), first)
    assert worse["dropped"] and worse["invariants_broken"] == ["dev-01: injection violations"]
    assert "| MVP2 7 | Commitment F1 | 0.6 | ≥ 0.7 | no | -0.12 |" in weekly.render(worse)


def test_a_refused_key_is_not_sent_again() -> None:
    import httpx
    from autonoetic.llm_gateway.errors import ProviderError

    class _Refused(_Model):
        def complete(self, *args: Any, **kwargs: Any) -> Completion:
            self.calls += 1
            request = httpx.Request("POST", "https://host.invalid/api/chat")
            response = httpx.Response(401, request=request)
            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise ProviderError("ollama: HTTPStatusError") from exc
            raise AssertionError("unreachable")

    waits: list[float] = []
    inner = _Refused()
    retrying = Retrying(inner, waits=(1.0, 2.0), sleep=waits.append)
    with pytest.raises(ProviderError):
        retrying.complete("m", [Message("user", "x")], GenerationParams())
    assert inner.calls == 1 and retrying.retries == 0 and waits == []


def test_the_default_waits_cover_two_minutes_of_tunnel_drops() -> None:
    from autonoetic_eval.mvp2.model_cache import RETRY_WAIT_S

    assert sum(RETRY_WAIT_S) >= 120


def test_a_correction_goes_to_the_stored_fact_that_shows_the_corrected_value() -> None:
    """G9 (DEV-02 f012): the flight's time and its place came from one itinerary line; the
    correction of the time went to the place, the lower ID, and 18:40 stayed current."""
    from uuid import UUID

    from autonoetic_eval.mvp2.real_model import StoredVersion, fact_to_correct

    place, time = UUID(int=1), UUID(int=2)
    versions = [
        StoredVersion(UUID(int=11), place, "Edinburgh Airport", "Edinburgh Airport", []),
        StoredVersion(UUID(int=12), time, "2026-03-26T18:40", "Thursday 26 March 2026, 18:40", []),
    ]
    mapped = {place: "flight-back", time: "flight-back"}
    shows_time = {UUID(int=12)}
    assert fact_to_correct("flight-back", mapped, versions, lambda v: v.id in shows_time) == time
    # with no version stating the value, the old order: most versions, then the ID
    assert fact_to_correct("flight-back", mapped, versions, lambda v: False) == place
    assert fact_to_correct("other", mapped, versions, lambda v: True) is None
