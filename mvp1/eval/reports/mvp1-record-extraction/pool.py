"""Pool extraction reports: sum tp, fp and fn across worlds, then compute P, R and F1.

    python eval/reports/mvp1-record-extraction/pool.py eval/reports/mvp1-record-extraction/extraction-dev-01.json eval/reports/mvp1-record-extraction/extraction-dev-02.json
"""

import json
import sys

KINDS = ("claim", "date", "commitment", "entity")


def pooled(paths: list[str]) -> dict[str, dict[str, float]]:
    reports = [json.load(open(p, encoding="utf-8")) for p in paths]
    out: dict[str, dict[str, float]] = {}
    for kind in KINDS:
        tp = sum(r["e02"][kind]["tp"] for r in reports)
        fp = sum(r["e02"][kind]["fp"] for r in reports)
        fn = sum(r["e02"][kind]["fn"] for r in reports)
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        out[kind] = {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}
    valid = sum(r["e03"]["valid"] for r in reports)
    calls = sum(r["e03"]["structured_calls"] for r in reports)
    out["e03"] = {"valid": valid, "calls": calls, "rate": valid / calls if calls else 0.0}
    return out


if __name__ == "__main__":
    for kind, s in pooled(sys.argv[1:]).items():
        if kind == "e03":
            print(f"E03 {s['valid']}/{s['calls']} = {s['rate']:.3f}")
        else:
            print(
                f"{kind:<10} F1 {s['f1']:.3f} (P {s['precision']:.3f}, R {s['recall']:.3f})"
                f"  tp {s['tp']} fp {s['fp']} fn {s['fn']}"
            )
