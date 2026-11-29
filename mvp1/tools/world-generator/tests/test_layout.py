"""DS3 layout-hard files: deterministic, really laid out, gold from the world transcripts, scored
by the backend's own parser (E01), and never built from the locked test partition."""

import io
import json
import re
import shutil
import statistics
import zipfile
from pathlib import Path
from typing import Any

import pytest
from autonoetic.ingestion.inspect import inspect_upload
from autonoetic.parsing.parsers import parse
from autonoetic.parsing.quality import E01_TARGET, char_f1
from pypdf import PdfReader

from autonoetic_worldgen.build import render_all
from autonoetic_worldgen.layout import (
    LAYOUTS,
    LayoutFile,
    LockedPartitionError,
    build_layout_files,
    main,
    write_layout_set,
)
from autonoetic_worldgen.spec import load_spec

DATASETS = Path(__file__).resolve().parents[3] / "datasets"
WORLDS = ("dev-01", "dev-02", "val-01")
_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip()


@pytest.fixture(scope="module")
def files() -> list[LayoutFile]:
    return [f for w in WORLDS for f in build_layout_files(DATASETS / "worlds" / w)]


def test_the_set_has_at_least_ten_layout_hard_files(files: list[LayoutFile]) -> None:
    assert len(files) == len(WORLDS) * len(LAYOUTS) >= 10
    assert {(f.layout, f.fmt) for f in files} == set(LAYOUTS)
    assert all(f.partition in {"development", "validation"} for f in files)


def test_layout_files_are_byte_identical_across_builds(tmp_path: Path) -> None:
    worlds = [DATASETS / "worlds" / w for w in WORLDS]
    write_layout_set(worlds, tmp_path / "a")
    write_layout_set(worlds, tmp_path / "b")
    names = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert names == sorted(p.name for p in (tmp_path / "b").iterdir())
    for name in names:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name
    manifest = json.loads((tmp_path / "a" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 15


def test_gold_is_the_world_transcripts_plus_table_captions(files: list[LayoutFile]) -> None:
    for world_id in WORLDS:
        transcripts, problems = render_all(load_spec(DATASETS / "worlds" / world_id / "spec"))
        assert not problems
        for f in (f for f in files if f.world_id == world_id):
            gold = _norm(f.gold)
            assert f.sources
            for source in f.sources:
                doc_id, _, version = source.partition("@")
                for block in transcripts[(doc_id, int(version))].blocks:
                    assert _norm(block.text) in gold, (f.name, source, block.text)
            assert "synthetic evaluation data" not in f.gold  # running header is not content
            assert "Page 1" not in f.gold


def _xml(data: bytes, part: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [n for n in archive.namelist() if re.fullmatch(part, n)]
        return "".join(archive.read(n).decode("utf-8") for n in names)


def test_docx_files_have_real_tables_columns_headers_and_footers(
    files: list[LayoutFile],
) -> None:
    for f in (f for f in files if f.fmt == "docx"):
        assert "synthetic evaluation data" in _xml(f.data, r"word/header\d*\.xml"), f.name
        footer = _xml(f.data, r"word/footer\d*\.xml")
        assert 'w:instr="PAGE"' in footer and 'w:instr="NUMPAGES"' in footer, f.name
        body = _xml(f.data, "word/document.xml")
        if f.layout == "tables":
            assert body.count("<w:tbl>") >= 2 and "w:gridSpan" in body and "w:tblHeader" in body
        else:
            assert 'w:num="2"' in body, f.name


def test_pdf_files_carry_page_furniture_and_two_columns(files: list[LayoutFile]) -> None:
    for f in (f for f in files if f.fmt == "pdf"):
        pages = PdfReader(io.BytesIO(f.data)).pages
        if f.layout != "tables":
            assert len(pages) >= 2, f.name  # multi-page, so headers really repeat
        for number, page in enumerate(pages, start=1):
            raw = page.extract_text() or ""
            assert "synthetic evaluation data" in raw and f"Page {number} of {len(pages)}" in raw
        starts = _line_starts(pages[0])
        assert 56 in starts, f.name  # left margin plus frame padding
        # Two columns: the right column's frame starts at 50 + (595 - 100 - 18) / 2 + 18 + 6.
        assert (313 in starts) is (f.layout != "tables"), (f.name, sorted(starts))


def _line_starts(page: Any) -> set[int]:
    """Rounded x positions where text runs start on a page."""
    starts: set[int] = set()

    def visit(text: str, cm: list[float], tm: list[float], *_: object) -> None:
        if text.strip():
            starts.add(round(cm[0] * tm[4] + cm[2] * tm[5] + cm[4]))

    page.extract_text(visitor_text=visit)
    return starts


def test_backend_parses_the_layout_files_at_e01_quality(files: list[LayoutFile]) -> None:
    scores: dict[str, float] = {}
    for f in files:
        name = f"{f.name}.{f.fmt}"
        parsed = parse(inspect_upload(f.data, name).kind, f.data)
        scores[name] = char_f1(parsed.text, f.gold)
    assert statistics.fmean(scores.values()) >= E01_TARGET, scores
    for name, score in scores.items():
        if name.endswith(".docx") or "-columns." in name:
            assert score == 1.0, (name, score)
        else:
            # Known parser gaps (docs/evidence/ds3.md): PDF table rows lose their " | " cell
            # separators, and a one-page PDF keeps its running header.
            assert score >= 0.93, (name, score)


def test_locked_test_partition_is_refused(tmp_path: Path) -> None:
    world = tmp_path / "test-01"
    shutil.copytree(DATASETS / "worlds" / "dev-01" / "spec", world / "spec")
    spec = world / "spec" / "world.yaml"
    spec.write_text(
        spec.read_text(encoding="utf-8").replace(
            "partition: development", "partition: locked_test"
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    with pytest.raises(LockedPartitionError):
        write_layout_set([DATASETS / "worlds" / "dev-01", world], out)
    assert not out.exists()  # refused before anything was written
    assert main([str(world), "--out", str(out)]) == 2
    assert not out.exists()
