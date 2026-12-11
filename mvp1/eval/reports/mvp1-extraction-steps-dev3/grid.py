"""Pooled DEV claim, date, commitment and entity F1 of a run folder's saved drafts, replayed with
each set of extraction steps and both scorers. No model call.

    uv run --package autonoetic-eval python eval/reports/mvp1-extraction-steps-dev3/grid.py \
        eval/reports/mvp1-extraction-qwen-v2-drafts-dev3 "" roles roles+spans+exclusions
"""

import json
import sys
from pathlib import Path

from autonoetic_eval.extraction_eval import KINDS, _f1, replay

COUNTS = ("tp", "fp", "fn")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    run = Path(sys.argv[1])
    sets = [s.split("+") if s else [] for s in sys.argv[2:]] or [[]]
    worlds = [w for w in ("dev-01", "dev-02") if (run / f"extraction-{w}.json").exists()]
    reports = {
        w: json.loads((run / f"extraction-{w}.json").read_text(encoding="utf-8")) for w in worlds
    }
    print("worlds", worlds)
    for steps in sets:
        for role_span in ("value", "person"):
            totals = {k: dict.fromkeys(COUNTS, 0) for k in KINDS}
            for w in worlds:
                report = replay(
                    reports[w],
                    Path("datasets/worlds") / w,
                    steps=frozenset(steps),
                    role_span=role_span,
                )
                for k in KINDS:
                    for c in COUNTS:
                        totals[k][c] += report["e02"][k][c]
            f = {k: _f1(totals[k]) for k in KINDS}
            claim = f["claim"]
            print(
                f"{'+'.join(steps) or 'none':<26} scorer {role_span:<6}"
                f" claim {claim['f1']:.3f} (P {claim['precision']:.3f} R {claim['recall']:.3f}"
                f" tp {claim['tp']} fp {claim['fp']} fn {claim['fn']})"
                f" date {f['date']['f1']:.3f} commit {f['commitment']['f1']:.3f}"
                f" entity {f['entity']['f1']:.3f}"
            )


if __name__ == "__main__":
    main()
