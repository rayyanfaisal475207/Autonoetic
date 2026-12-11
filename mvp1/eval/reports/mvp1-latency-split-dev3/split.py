"""Split condition C first-token time into model time on the host, tunnel round trips and
backend time, from a baseline's saved cases (Ollama's own timings per model call).

    uv run --package autonoetic-eval python eval/reports/mvp1-latency-split-dev3/split.py \
        eval/reports/mvp1-baseline-qwen-final dev-01,dev-02,val-01
"""

import json
import sys
from pathlib import Path
from typing import Any

from autonoetic_eval.harness.runner import percentile


def pct(values: list[float], q: float) -> float:
    return percentile(list(values), q) or 0.0


def split(case: dict[str, Any]) -> dict[str, Any]:
    calls = [k for s in case["steps"] for k in s.get("calls", [])]
    embed = next((s.get("embed_ms") for s in case["steps"] if s["name"] == "retrieve"), None)
    return {
        "ft": case["first_token_ms"],
        "ret": case["retrieval_ms"],
        "embed": embed or 0,
        "host": sum(k["server_ms"] for k in calls),
        "net": sum(k["ms"] - k["server_ms"] for k in calls),
        "backend": case["first_token_ms"] - case["retrieval_ms"] - sum(k["ms"] for k in calls),
        "prefill": sum(k["prefill_ms"] for k in calls),
        "decode": sum(k["decode_ms"] for k in calls),
        "load": sum(k["load_ms"] for k in calls),
        "n": len(calls),
        "per_call_net": [k["ms"] - k["server_ms"] for k in calls],
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    run, worlds = Path(sys.argv[1]), sys.argv[2].split(",")
    rows = {}
    for w in worlds:
        cases = json.loads((run / f"{w}-cases.json").read_text(encoding="utf-8"))["C"]
        rows[w] = [
            split(c) for c in cases if not c.get("error") and c.get("first_token_ms") is not None
        ]
    per_call = [x for w in worlds for r in rows[w] for x in r["per_call_net"]]
    net = pct(per_call, 0.5)
    print(
        f"network per model call: p50 {net:.0f} ms, p95 {pct(per_call, 0.95):.0f} ms"
        f" over {len(per_call)} calls"
    )
    print(
        "| World | cases | first token p50 / p95 | retrieval p50 (embed) | host model p50"
        " (prefill / decode / load) | tunnel, model calls p50 | backend p50"
        " | est. co-located p50 / p95 |"
    )
    for w in worlds:
        r = rows[w]
        est = [x["ft"] - x["net"] - min(net, x["embed"]) for x in r]
        kept = [x["ft"] - x["net"] for x in r]

        def g(key: str, q: float = 0.5, r: list[dict[str, Any]] = r) -> float:
            return pct([x[key] for x in r], q)

        print(
            f"| {w} | {len(r)} | {g('ft'):.0f} / {g('ft', 0.95):.0f}"
            f" | {g('ret'):.0f} ({g('embed'):.0f})"
            f" | {g('host'):.0f} ({g('prefill'):.0f} / {g('decode'):.0f} / {g('load'):.0f})"
            f" | {g('net'):.0f} | {g('backend'):.0f}"
            f" | {pct(est, 0.5):.0f} / {pct(est, 0.95):.0f}"
            f" (retrieval unchanged: {pct(kept, 0.5):.0f} / {pct(kept, 0.95):.0f}) |"
        )
        calls: dict[int, int] = {}
        for x in r:
            calls[x["n"]] = calls.get(x["n"], 0) + 1
        print("   model calls per case:", dict(sorted(calls.items())))


if __name__ == "__main__":
    main()
