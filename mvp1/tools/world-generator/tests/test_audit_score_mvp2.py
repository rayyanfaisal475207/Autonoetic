"""The MVP 2 audit score (audit-score-google; DS5/DS6), on DEV-02's sheets filled in a test:
blank rows, A/B agreement and Cohen's kappa for every double-annotated sheet, disagreements
without a final answer, rejected gold, flagged single-reviewer rows, completeness, a kept
sign-off, and the refusals."""

import csv
import io
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from autonoetic_worldgen.__main__ import main
from autonoetic_worldgen.audit import AuditError
from autonoetic_worldgen.audit_mvp2 import (
    ANSWER_COLUMNS,
    SUMMARY,
    score_mvp2_sheets,
    write_mvp2_sheets,
)
from autonoetic_worldgen.build import build_world
from autonoetic_worldgen.google_build import build_google
from autonoetic_worldgen.layout import LockedPartitionError

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
DOUBLE = {  # sheet: (A, B, final)
    "mvp2-identity.csv": ("same_A_Y_N", "same_B_Y_N", "same_final_Y_N"),
    "mvp2-relations.csv": ("correct_A_Y_N", "correct_B_Y_N", "correct_final_Y_N"),
    "mvp2-ds2-spans.csv": ("A_correct_Y_N", "B_correct_Y_N", "final_Y_N"),
}


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    path = tmp_path_factory.mktemp("score") / "dev-02"
    shutil.copytree(DATASETS / "worlds" / "dev-02" / "spec", path / "spec")
    build_world(path)
    build_google(path)
    yield path


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _write(path: Path, rows: list[dict[str, str]]) -> None:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text("﻿" + out.getvalue(), encoding="utf-8")


def _fill(sheets: Path, *, adjudicate: bool) -> None:
    """Fill every sheet: Y everywhere, except one A/B disagreement per double sheet (resolved only
    when ``adjudicate``) and one N in the cases sheet."""
    for name, columns in ANSWER_COLUMNS.items():
        rows = _read(sheets / name)
        for index, row in enumerate(rows):
            for column in columns:
                if column.endswith("_Y_N"):
                    row[column] = "Y"
            if name in DOUBLE:
                a, b, final = DOUBLE[name]
                if name == "mvp2-identity.csv":  # A and B judge "same person?" against gold
                    row[a] = row[b] = row["gold_same"]
                row[final] = row[a] if adjudicate or index else ""
                if index == 0:
                    row[b] = "N" if row[a] == "Y" else "Y"
            if name == "mvp2-meetings.csv" and row["complexity"] != "high":
                row["gold_complete_B_Y_N"] = row["gold_complete_final_Y_N"] = ""
            if name == "mvp2-cases.csv" and index == 0:
                row["answerable_Y_N"], row["comment"] = "N", "the evidence is a week late"
        _write(sheets / name, rows)


def test_blank_sheets_are_scored_as_not_complete(world: Path, tmp_path: Path) -> None:
    write_mvp2_sheets(world, tmp_path)
    score = score_mvp2_sheets(world, tmp_path)
    assert not score.complete
    assert "row(s) still to fill" in score.text and "**Not complete.**" in score.text
    assert (tmp_path / SUMMARY).read_text(encoding="utf-8") == score.text


def test_agreement_kappa_and_unresolved_disagreements(world: Path, tmp_path: Path) -> None:
    write_mvp2_sheets(world, tmp_path)
    _fill(tmp_path, adjudicate=False)
    score = score_mvp2_sheets(world, tmp_path)
    assert not score.complete  # three disagreements have no final answer
    assert score.text.count("no final answer for") == 3
    assert "| DS5a identity pairs (`mvp2-identity.csv`) |" in score.text
    assert "Cohen's kappa" in score.text
    assert "`dev-02-c" in score.text and "the evidence is a week late" in score.text
    _fill(tmp_path, adjudicate=True)
    score = score_mvp2_sheets(world, tmp_path)
    assert score.complete, score.text
    assert "Every sheet is filled and every disagreement adjudicated." in score.text
    # the high-complexity meeting rows need two reviewers; the others one
    meetings = [line for line in score.text.splitlines() if "mvp2-meetings.csv" in line][0]
    assert "| 8 |" in meetings  # 2 high scenarios x 4 rows


def test_rejected_gold_and_the_sign_off(world: Path, tmp_path: Path) -> None:
    write_mvp2_sheets(world, tmp_path)
    _fill(tmp_path, adjudicate=True)
    rows = _read(tmp_path / "mvp2-relations.csv")
    rows[1]["correct_A_Y_N"] = rows[1]["correct_B_Y_N"] = rows[1]["correct_final_Y_N"] = "N"
    rows[1]["comment"] = "the supervisor changed in April"
    _write(tmp_path / "mvp2-relations.csv", rows)
    score = score_mvp2_sheets(world, tmp_path)
    assert score.complete and "the supervisor changed in April" in score.text
    summary = tmp_path / SUMMARY
    summary.write_text(score.text + "\n## Sign-off\n\n| Role | Name |\n", encoding="utf-8")
    again = score_mvp2_sheets(world, tmp_path)
    assert again.text.endswith("## Sign-off\n\n| Role | Name |\n")


def test_the_command_and_its_refusals(world: Path, tmp_path: Path) -> None:
    copy = tmp_path / "dev-02"
    shutil.copytree(world, copy, ignore=shutil.ignore_patterns("documents", "drive", "gmail"))
    with pytest.raises(AuditError, match="audit-sheets-google"):
        score_mvp2_sheets(copy, tmp_path / "none")
    assert main(["audit-score-google", str(copy)]) == 1
    path = copy / "spec" / "world.yaml"
    spec = path.read_text(encoding="utf-8")
    path.write_text(spec.replace("partition: development", "partition: locked_test"), "utf-8")
    with pytest.raises(LockedPartitionError):
        score_mvp2_sheets(copy, tmp_path)
    assert main(["audit-score-google", str(copy)]) == 2
