"""Human audit worksheets: written from a built world, sampled fairly, never overwrite answers."""

import csv
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from autonoetic_worldgen.__main__ import main
from autonoetic_worldgen.audit import (
    ANSWER_COLUMNS,
    AuditError,
    accepted,
    cohen_kappa,
    reserved,
    score_sheets,
    write_sheets,
)
from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.layout import LockedPartitionError

DATASETS = Path(__file__).resolve().parents[3] / "datasets"


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    root = tmp_path_factory.mktemp("datasets")
    path = root / "worlds" / "dev-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", path / "spec")
    build_world(path)
    yield path


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\r\n")
        writer.writeheader()
        writer.writerows(rows)


def test_sheets_cover_the_checklist_and_are_deterministic(world: Path, tmp_path: Path) -> None:
    report = write_sheets(world, tmp_path / "a")
    assert report.files == sorted([*ANSWER_COLUMNS, "README.md"])
    again = write_sheets(world, tmp_path / "b")
    for name in report.files:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    # Blank sheets may be regenerated in place.
    write_sheets(world, tmp_path / "a")

    out = tmp_path / "a"
    assert len(_rows(out / "cases.csv")) == 30
    assert (out / "cases.csv").read_bytes().startswith(b"\xef\xbb\xbf")  # Excel reads UTF-8
    dates = _rows(out / "dates.csv")
    assert any(r["format"] == "pdf" for r in dates) and any(
        r["format"] == "calendar" for r in dates
    )
    assert all("time zone" not in r["as_written"] for r in dates if r["format"] == "calendar")
    urdu = _rows(out / "roman-urdu.csv")
    assert urdu and any(r["source"].startswith("question ") for r in urdu)
    readme = (out / "README.md").read_text(encoding="utf-8")
    assert "Ali Khan" in readme and "SE Office" in readme  # collision group, shared inbox
    # Not RFC 2606 names, but accepted on purpose; nothing else is unreserved in DEV-01.
    assert "Accepted on 2026-12-03" in readme and "`example.edu`" in readme
    assert "**not** reserved" not in readme
    assert again.sampled_spans == report.sampled_spans


def test_the_ds2_sample_is_a_fifth_of_the_gold_one_version_per_document(
    world: Path, tmp_path: Path
) -> None:
    report = write_sheets(world, tmp_path)
    assert report.sampled_spans >= 0.2 * report.gold_spans
    docs = _rows(tmp_path / "ds2-docs.csv")
    names = [d["document"].split("@")[0] for d in docs]
    assert len(names) == len(set(names))
    borderline = {n for n, d in zip(names, docs, strict=True) if d["borderline"] == "yes"}
    assert {"cs401-syllabus", "hackathon-flyer", "society-event-plan", "cs403-a2-brief"} <= (
        borderline
    )
    spans = _rows(tmp_path / "ds2-spans.csv")
    assert len(spans) == report.sampled_spans
    assert all(s["quote"] in s["sentence"] for s in spans)


def test_answers_are_never_overwritten(world: Path, tmp_path: Path) -> None:
    write_sheets(world, tmp_path)
    rows = _rows(tmp_path / "cases.csv")
    rows[0]["comment"] = "checked"
    _write_rows(tmp_path / "cases.csv", rows)
    with pytest.raises(AuditError, match="already hold answers"):
        write_sheets(world, tmp_path)
    assert _rows(tmp_path / "cases.csv")[0]["comment"] == "checked"


def test_a_changed_unbuilt_or_locked_world_is_refused(world: Path, tmp_path: Path) -> None:
    copy = tmp_path / "worlds" / "dev-01"
    shutil.copytree(world, copy)
    transcript = next((copy / "transcripts").rglob("*.txt"))
    transcript.write_text("edited by hand", encoding="utf-8")
    with pytest.raises(AuditError, match="doesn't match its manifest"):
        write_sheets(copy, tmp_path / "out")

    unbuilt = tmp_path / "unbuilt" / "dev-01"
    shutil.copytree(world / "spec", unbuilt / "spec")
    with pytest.raises(AuditError, match="not built"):
        write_sheets(unbuilt, tmp_path / "out")

    locked = tmp_path / "locked" / "test-01"
    shutil.copytree(world / "spec", locked / "spec")
    spec = locked / "spec" / "world.yaml"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "partition: development", "partition: locked_test"
        ),
        encoding="utf-8",
    )
    with pytest.raises(LockedPartitionError):
        write_sheets(locked, tmp_path / "out")
    assert main(["audit-sheets", str(locked)]) == 2


def test_the_score_reports_agreement_gaps_and_rejections(world: Path, tmp_path: Path) -> None:
    write_sheets(world, tmp_path)
    blank = score_sheets(world, tmp_path)
    assert not blank.complete and "Not complete" in blank.text

    spans = _rows(tmp_path / "ds2-spans.csv")
    for i, row in enumerate(spans):
        row["A_correct_Y_N"] = "Y"
        row["B_correct_Y_N"] = "N" if i == 0 else "Y"
    _write_rows(tmp_path / "ds2-spans.csv", spans)
    partial = score_sheets(world, tmp_path)
    assert "without a final answer: 1" in partial.text and not partial.complete

    spans[0]["final_Y_N"], spans[0]["final_note"] = "N", "a heading, not a fact"
    _write_rows(tmp_path / "ds2-spans.csv", spans)
    for name, columns in (
        ("cases.csv", ("answerable_Y_N", "variants_fair_Y_N", "forbidden_complete_Y_N")),
        ("dates.csv", ("reads_correctly_Y_N",)),
        ("roman-urdu.csv", ("natural_Y_N",)),
    ):
        rows = _rows(tmp_path / name)
        for row in rows:
            for column in columns:
                row[column] = "y"  # lower case is accepted
        _write_rows(tmp_path / name, rows)
    done = score_sheets(world, tmp_path)
    assert done.complete, done.text
    assert "Gold spans rejected in the final column: 1" in done.text
    assert "a heading, not a fact" in done.text
    assert (tmp_path / "summary.md").read_text(encoding="utf-8") == done.text
    # A sign-off people add survives re-scoring.
    summary = tmp_path / "summary.md"
    summary.write_text(done.text + "\n## Sign-off\n\nAuditor: A. Person\n", encoding="utf-8")
    again = score_sheets(world, tmp_path)
    kept = summary.read_text(encoding="utf-8")
    assert kept.startswith(again.text.split("\n## Sign-off")[0])
    assert kept.endswith("## Sign-off\n\nAuditor: A. Person\n")


def test_kappa_and_reserved_names() -> None:
    assert cohen_kappa([("Y", "Y"), ("N", "N")]) == 1.0
    assert cohen_kappa([("Y", "N"), ("N", "Y")]) == -1.0
    # 8 agreements of 10: p_o 0.8, p_e 0.5 -> 0.6
    pairs = [("Y", "Y")] * 4 + [("N", "N")] * 4 + [("Y", "N"), ("N", "Y")]
    assert cohen_kappa(pairs) == pytest.approx(0.6)
    assert cohen_kappa([]) is None
    for name in ("example.com", "larkspur.example.com", "group.calendar.example.org", "x.test"):
        assert reserved(name)
    for name in ("example.edu", "student.example.edu", "gmail.com", "examples.com"):
        assert not reserved(name)
    assert accepted("student.example.edu") and not accepted("gmail.com")
