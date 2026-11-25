"""Run a scorecard suite from the command line.

    uv run --package autonoetic-eval python -m autonoetic_eval.scorecards run \\
        eval/scorecards/suites/gateway-smoke.yaml --repeats 3

Routes come from the ``AUTONOETIC_LLM_*`` settings, exactly as the backend reads them. With no
settings every route is the stub, which costs nothing. A hosted model runs only with
``AUTONOETIC_LLM_HOSTED_ENABLED=true`` and stops at ``AUTONOETIC_LLM_HOSTED_SPEND_CAP_USD``.
"""

import argparse
import json
from pathlib import Path

from autonoetic.clock import system_clock
from autonoetic.config import get_settings
from autonoetic.llm_gateway import RecordingAuditSink, build_gateway

from autonoetic_eval.scorecards.runner import run_suite
from autonoetic_eval.scorecards.suite import load_suite

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "scorecards" / "runs"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="autonoetic-scorecard")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="run a suite and write its report")
    run.add_argument("suite", type=Path)
    run.add_argument("--repeats", type=int, default=3)
    run.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)

    suite = load_suite(args.suite)
    audit = RecordingAuditSink()
    gateway = build_gateway(get_settings(), clock=system_clock, audit=audit)
    report = run_suite(suite, gateway, repeats=args.repeats, started_at=system_clock.now())
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{suite.suite_id}-{report['run_id']}.json"
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    results = report["results"]
    print(f"{suite.suite_id} v{suite.version}: score {results['score']['mean']:.3f}")
    print(f"  ± {results['score']['sd']:.3f} over {args.repeats} runs")
    validity = results["schema_validity"]
    if validity["rate"] is not None:
        print(f"  schema validity {validity['rate']:.1%} ({validity['repaired']} repaired)")
    print(f"  cost ${results['usage']['cost_usd']:.4f}; refused calls: {len(audit.records)}")
    print(f"  report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
