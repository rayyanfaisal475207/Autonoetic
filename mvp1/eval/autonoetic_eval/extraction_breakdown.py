"""Where claim F1 is lost: a breakdown of saved extraction predictions, without a model.

Reads one or more ``extraction_eval`` reports (each keeps every prediction) with their worlds'
gold and transcripts, matches them exactly as ``extraction_eval.match`` does (same kind,
IoU >= 0.5, one-to-one, greedy in prediction order), and explains each error:

* a **missed** claim (false negative), by gold predicate and by document kind, and why: no
  prediction near it (``not extracted``); a claim prediction overlapping it below IoU 0.5
  (``span boundary``); extracted as a date instead (``typed as date``); only an entity name
  there (``entity only``);
* a **false positive** claim: overlapping a gold claim below IoU 0.5 (``span boundary``), on a
  gold date or entity or commitment span (``wrong kind``), or on text with no gold at all
  (``not in gold``), with its text;
* date errors: a date prediction on a gold date span with a different value (``value``), or
  with no gold date (``not in gold``); missed dates.

    uv run --package autonoetic-eval python -m autonoetic_eval.extraction_breakdown \\
        eval/reports/<run>/extraction-dev-01.json eval/reports/<run>/extraction-dev-02.json
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

from autonoetic_eval.extraction_eval import IOU, _iou, _same_value, world_documents

DATASETS = Path(__file__).resolve().parents[2] / "datasets" / "worlds"


def _overlap(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return min(a[1], b[1]) > max(a[0], b[0])


def _greedy(preds: list[dict[str, Any]], golds: list[dict[str, Any]], kind: str) -> dict[int, int]:
    """prediction index -> gold index, as ``extraction_eval.match`` pairs them."""
    used: set[int] = set()
    pairs: dict[int, int] = {}
    for p_i, pred in enumerate(preds):
        best, best_iou = None, IOU
        for g_i, g in enumerate(golds):
            if g_i in used:
                continue
            score = _iou((pred["start"], pred["end"]), (g["char_start"], g["char_end"]))
            if score >= best_iou and (kind != "date" or _same_value(pred["value"], g["value"])):
                best, best_iou = g_i, score
        if best is not None:
            used.add(best)
            pairs[p_i] = best
    return pairs


def breakdown(report: dict[str, Any], world: Path) -> dict[str, Any]:
    gold: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for line in (world / "gold" / "extraction.jsonl").read_text(encoding="utf-8").splitlines():
        if line:
            span = json.loads(line)
            gold[(span["doc_id"], span["version"])].append(span)
    spec = yaml.safe_load((world / "spec" / "documents.yaml").read_text(encoding="utf-8"))
    kinds = {d["doc_id"]: d["kind"] for d in spec["documents"]}
    texts = {(d.doc_id, d.version): d.text for d in world_documents(world)}
    out: dict[str, Any] = {
        "fn": [],  # (predicate, doc kind, reason, gold quote)
        "fp": [],  # (reason, text, predicate or None)
        "date_fp": [],
        "date_fn": [],
        "commitment_fn": [],
        "tp_by_predicate": Counter(),
        "gold_by_predicate": Counter(),
    }
    for document in report["documents"]:
        key = (document["doc_id"], document["version"])
        text = texts[key]
        golds = gold[key]
        preds = document.get("predictions") or []
        by_kind = {k: [p for p in preds if p["kind"] == k] for k in ("claim", "date", "entity")}
        g_kind = {
            k: [g for g in golds if g["kind"] == k]
            for k in ("claim", "date", "entity", "commitment")
        }
        doc_kind = kinds.get(document["doc_id"], "?")
        pairs = _greedy(by_kind["claim"], g_kind["claim"], "claim")
        matched_gold = set(pairs.values())
        for g_i, g in enumerate(g_kind["claim"]):
            out["gold_by_predicate"][g["predicate"]] += 1
            if g_i in matched_gold:
                out["tp_by_predicate"][g["predicate"]] += 1
                continue
            span = (g["char_start"], g["char_end"])
            if any(_overlap(span, (p["start"], p["end"])) for p in by_kind["claim"]):
                reason = "span boundary"
            elif any(_overlap(span, (p["start"], p["end"])) for p in by_kind["date"]):
                reason = "typed as date"
            elif any(_overlap(span, (p["start"], p["end"])) for p in by_kind["entity"]):
                reason = "entity only"
            else:
                reason = "not extracted"
            out["fn"].append((g["predicate"], doc_kind, reason, g["quote"]))
        for p_i, p in enumerate(by_kind["claim"]):
            if p_i in pairs:
                continue
            span = (p["start"], p["end"])
            if any(_overlap(span, (g["char_start"], g["char_end"])) for g in g_kind["claim"]):
                reason = "span boundary"
            elif any(
                _overlap(span, (g["char_start"], g["char_end"]))
                for k in ("date", "entity", "commitment")
                for g in g_kind[k]
            ):
                reason = "wrong kind"
            else:
                reason = "not in gold"
            out["fp"].append((reason, text[p["start"] : p["end"]], p.get("predicate"), doc_kind))
        d_pairs = _greedy(by_kind["date"], g_kind["date"], "date")
        for p_i, p in enumerate(by_kind["date"]):
            if p_i in d_pairs:
                continue
            span = (p["start"], p["end"])
            on_gold = [
                g for g in g_kind["date"] if _overlap(span, (g["char_start"], g["char_end"]))
            ]
            reason = "value" if on_gold else "not in gold"
            gold_value = on_gold[0]["value"] if on_gold else None
            out["date_fp"].append((reason, text[p["start"] : p["end"]], p["value"], gold_value))
        matched_dates = set(d_pairs.values())
        for g_i, g in enumerate(g_kind["date"]):
            if g_i not in matched_dates:
                out["date_fn"].append((g["predicate"], doc_kind, g["quote"], g["value"]))
        commitments = [p for p in preds if p["kind"] == "commitment"]
        c_pairs = set(_greedy(commitments, g_kind["commitment"], "commitment").values())
        out["commitment_fn"] += [
            (doc_kind, g["quote"]) for i, g in enumerate(g_kind["commitment"]) if i not in c_pairs
        ]
    return out


def _merge(parts: list[dict[str, Any]]) -> dict[str, Any]:
    merged: dict[str, Any] = {k: [] for k in ("fn", "fp", "date_fp", "date_fn", "commitment_fn")}
    merged["tp_by_predicate"], merged["gold_by_predicate"] = Counter(), Counter()
    for part in parts:
        for key, value in part.items():
            if isinstance(value, Counter):
                merged[key].update(value)
            else:
                merged[key] += value
    return merged


def render(b: dict[str, Any]) -> str:
    lines = ["### Missed claims (false negatives) by predicate", ""]
    lines += [
        "| Predicate | Gold | Found | Missed | Recall | Main reasons |",
        "|---|---|---|---|---|---|",
    ]
    reasons_by_pred: dict[str, Counter[str]] = defaultdict(Counter)
    for predicate, _kind, reason, _quote in b["fn"]:
        reasons_by_pred[predicate][reason] += 1
    for predicate, total in b["gold_by_predicate"].most_common():
        found = b["tp_by_predicate"][predicate]
        why = ", ".join(f"{r} {n}" for r, n in reasons_by_pred[predicate].most_common())
        lines.append(
            f"| `{predicate}` | {total} | {found} | {total - found} | {found / total:.2f} | {why} |"
        )
    fn_reasons = Counter(r for _p, _k, r, _q in b["fn"])
    lines += [
        "",
        f"Reasons, all missed claims ({len(b['fn'])}): "
        + ", ".join(f"{r} {n}" for r, n in fn_reasons.most_common()),
        "",
    ]
    lines += ["### Missed claims by document kind", ""]
    lines += ["| Document kind | Missed |", "|---|---|"]
    for kind, n in Counter(k for _p, k, _r, _q in b["fn"]).most_common():
        lines.append(f"| {kind} | {n} |")
    lines += ["", "### False-positive claims", ""]
    fp_reasons = Counter(r for r, _t, _p, _k in b["fp"])
    lines.append(
        f"{len(b['fp'])} in all: " + ", ".join(f"{r} {n}" for r, n in fp_reasons.most_common())
    )
    lines += [
        "",
        "| Reason | Predicted value span | Predicate | Document kind |",
        "|---|---|---|---|",
    ]
    for reason, text, predicate, kind in sorted(b["fp"]):
        shown = " ".join(text.split())[:70].replace("|", "/")
        lines.append(f"| {reason} | {shown} | {predicate or '–'} | {kind} |")
    lines += [
        "",
        "### Missed claims, each",
        "",
        "| Predicate | Reason | Gold quote | Document kind |",
        "|---|---|---|---|",
    ]
    for predicate, kind, reason, quote in sorted(b["fn"]):
        shown = " ".join(quote.split())[:70].replace("|", "/")
        lines.append(f"| `{predicate}` | {reason} | {shown} | {kind} |")
    lines += ["", "### Dates", ""]
    lines.append(
        f"Missed dates: {len(b['date_fn'])}; false-positive dates: {len(b['date_fp'])} "
        f"({', '.join(f'{r} {n}' for r, n in Counter(r for r, *_ in b['date_fp']).most_common())})."
    )
    lines += [
        "",
        "| Kind | Predicate or reason | Text | Predicted | Gold |",
        "|---|---|---|---|---|",
    ]
    for predicate, _kind, quote, value in b["date_fn"]:
        lines.append(f"| missed | `{predicate}` | {quote[:60]} | – | {value} |")
    for reason, text, value, gold_value in b["date_fp"]:
        lines.append(f"| false positive | {reason} | {text[:60]} | {value} | {gold_value or '–'} |")
    lines += ["", f"### Missed commitments ({len(b['commitment_fn'])})", ""]
    for kind, quote in b["commitment_fn"]:
        lines.append(f"- {kind}: {' '.join(quote.split())[:100]}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(prog="extraction-breakdown")
    parser.add_argument("reports", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    parts = []
    for path in args.reports:
        report = json.loads(path.read_text(encoding="utf-8"))
        parts.append(breakdown(report, DATASETS / report["world_id"]))
    text = render(_merge(parts))
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
