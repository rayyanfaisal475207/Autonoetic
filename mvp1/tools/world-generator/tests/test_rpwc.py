"""DS3 RPWC renders: 15 files from the RPWC v2 markdown documents, deterministic, really laid out,
gold equal to what the renderer wrote, and scored by the backend's own parser (E01)."""

import hashlib
import io
import json
import re
import statistics
import zipfile
from collections import Counter
from pathlib import Path

import pytest
from autonoetic.ingestion.inspect import inspect_upload
from autonoetic.parsing.parsers import parse
from autonoetic.parsing.quality import E01_TARGET, char_f1
from pypdf import PdfReader

from autonoetic_worldgen.rpwc import (
    EXCLUDED,
    RENDERS,
    RpwcFile,
    build_rpwc_files,
    load_document,
    main,
    parse_markdown,
    write_rpwc_set,
)

RPWC = Path(__file__).resolve().parents[4] / "model-eval" / "datasets" / "RPWC_v2"


@pytest.fixture(scope="module")
def files() -> list[RpwcFile]:
    return build_rpwc_files(RPWC)


def test_fifteen_renders_in_the_planned_mix(files: list[RpwcFile]) -> None:
    assert len(files) == len(RENDERS) == 15
    assert Counter(f.fmt for f in files) == {"pdf": 6, "docx": 6, "txt": 3}
    assert len({(f.name, f.fmt) for f in files}) == 15
    sources = {f.document.source for f in files}
    assert len(sources) == 12  # every RPWC v2 markdown document but the design notes
    assert all(s.endswith(".md") and EXCLUDED not in s for s in sources)
    with pytest.raises(ValueError):
        load_document(RPWC, EXCLUDED)


def test_renders_are_byte_identical_across_builds(tmp_path: Path) -> None:
    write_rpwc_set(RPWC, tmp_path / "a")
    assert main([str(RPWC), "--out", str(tmp_path / "b")]) == 0
    names = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert names == sorted(p.name for p in (tmp_path / "b").iterdir())
    for name in names:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes(), name
    manifest = json.loads((tmp_path / "a" / "manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["files"]) == 15
    for entry in manifest["files"]:
        for key, sha in (("file", "sha256"), ("gold", "gold_sha256")):
            data = (tmp_path / "a" / entry[key]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == entry[sha]
        source = (RPWC / entry["source"].removeprefix("RPWC_v2/")).read_bytes()
        assert hashlib.sha256(source).hexdigest() == entry["source_sha256"]


def test_markdown_blocks_and_gold() -> None:
    meta, blocks = parse_markdown(
        "---\ntitle: T\n---\n\n# Head\n\nOne\ntwo.\n\n| A | B |\n|---|---|\n| **x** | 1 |\n\n"
        "- item\n1. first\n\n---\nAfter the rule.\n"
    )
    assert meta == {"title": "T"}
    assert [(b.kind, b.plain) for b in blocks] == [
        ("h", "Head"),
        ("p", "One two."),
        ("row", "A | B"),
        ("row", "x | 1"),
        ("li", "- item"),
        ("li", "1. first"),
        ("p", "After the rule."),
    ]


def test_gold_is_the_markdown_body_without_markup(files: list[RpwcFile]) -> None:
    for f in files:
        source = (RPWC / f.document.source).read_text(encoding="utf-8")
        body = source.split("---", 2)[2]  # after the front matter
        assert f.gold.endswith("\n") and "**" not in f.gold and "|---" not in f.gold
        assert "synthetic evaluation data" not in f.gold and "Page 1" not in f.gold
        for line in body.splitlines():
            line = line.strip().lstrip("#").strip().replace("**", "")
            if line and not re.fullmatch(r"[|\-: ]+", line):
                cells = " | ".join(c.strip() for c in line.strip("|").split("|"))
                assert cells in f.gold, (f.name, line)


def _xml(data: bytes, part: str) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [n for n in archive.namelist() if re.fullmatch(part, n)]
        return "".join(archive.read(n).decode("utf-8") for n in names)


def test_files_carry_real_structure(files: list[RpwcFile]) -> None:
    for f in files:
        has_table = any(b.kind == "row" for b in f.document.blocks)
        has_list = any(b.kind == "li" for b in f.document.blocks)
        if f.fmt == "docx":
            body = _xml(f.data, "word/document.xml")
            assert "synthetic evaluation data" in _xml(f.data, r"word/header\d*\.xml")
            assert 'w:instr="NUMPAGES"' in _xml(f.data, r"word/footer\d*\.xml")
            assert 'w:val="Heading1"' in body, f.name
            assert ("<w:tbl>" in body and "w:tblHeader" in body) is has_table, f.name
            assert ('w:val="ListParagraph"' in body) is has_list, f.name
        elif f.fmt == "pdf":
            pages = PdfReader(io.BytesIO(f.data)).pages
            for number, page in enumerate(pages, start=1):
                raw = page.extract_text() or ""
                assert f"Page {number} of {len(pages)}" in raw, f.name
        else:
            text = f.data.decode("utf-8")
            assert text.startswith("# "), f.name
            assert (" | " in text) is has_table, f.name
    policy = next(f for f in files if f.name == "rpwc-assistant-policy" and f.fmt == "pdf")
    assert len(PdfReader(io.BytesIO(policy.data)).pages) >= 3  # a table splits across pages


def test_backend_parses_the_renders_at_e01_quality(files: list[RpwcFile]) -> None:
    scores = {}
    for f in files:
        name = f"{f.name}.{f.fmt}"
        scores[name] = char_f1(parse(inspect_upload(f.data, name).kind, f.data).text, f.gold)
    assert statistics.fmean(scores.values()) >= E01_TARGET, scores
    # Every render matches its gold exactly after whitespace normalisation (docs/evidence/ds3.md).
    assert all(score == 1.0 for score in scores.values()), scores
