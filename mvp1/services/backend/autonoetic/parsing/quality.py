"""E01 parsing quality: character-level F1 between parsed text and a gold transcript.

Both texts are compared after whitespace normalisation, so a different line wrap or a different
paragraph separator doesn't count as an error, but lost, duplicated or garbled characters do.

    python -m autonoetic.parsing.quality <folder>

reads every ``<name>.<pdf|docx|txt>`` with a matching ``<name>.gold.txt`` and prints the mean
and minimum F1. Target (Spec E01): mean char-F1 ≥ 0.98 on the DS3 parsing gold set.
"""

import argparse
import difflib
import re
import statistics
import sys
from dataclasses import dataclass
from pathlib import Path

from autonoetic.ingestion.inspect import inspect_upload
from autonoetic.parsing.parsers import parse

E01_TARGET = 0.98
_WS = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _WS.sub(" ", text).strip()


def char_f1(parsed: str, gold: str) -> float:
    a, b = _norm(parsed), _norm(gold)
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    matched = sum(
        block.size
        for block in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    )
    precision, recall = matched / len(a), matched / len(b)
    return 0.0 if matched == 0 else 2 * precision * recall / (precision + recall)


@dataclass(frozen=True)
class FileScore:
    name: str
    f1: float


def evaluate_folder(folder: Path) -> list[FileScore]:
    scores: list[FileScore] = []
    for path in sorted(folder.iterdir()):
        if path.suffix.lower() not in (".pdf", ".docx", ".txt") or path.name.endswith(".gold.txt"):
            continue
        gold = path.with_name(path.stem + ".gold.txt")
        if not gold.exists():
            continue
        data = path.read_bytes()
        parsed = parse(inspect_upload(data, path.name).kind, data)
        scores.append(FileScore(path.name, char_f1(parsed.text, gold.read_text(encoding="utf-8"))))
    return scores


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    scores = evaluate_folder(args.folder)
    if not scores:
        print("no files with .gold.txt transcripts found", file=sys.stderr)
        return 2
    mean = statistics.fmean(s.f1 for s in scores)
    worst = min(scores, key=lambda s: s.f1)
    print(f"E01 char-F1: mean {mean:.4f}, min {worst.f1:.4f} ({worst.name}), files {len(scores)}")
    return 0 if mean >= E01_TARGET else 1


if __name__ == "__main__":
    raise SystemExit(main())
