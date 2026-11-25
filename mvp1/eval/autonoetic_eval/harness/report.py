"""Markdown report for one harness evaluation."""

from typing import Any

COLUMNS = [
    ("cases", "Cases"),
    ("e06_recall_at_10", "E06 Recall@10"),
    ("e06_mrr", "E06 MRR"),
    ("e06_ndcg_at_10", "E06 nDCG@10"),
    ("behaviour_accuracy", "Behaviour"),
    ("answer_match_rate", "Answer match"),
    ("forbidden_claims", "Forbidden claims"),
    ("e08_grounded_rate_stub", "E08 grounded (stub)"),
    ("e13_violations", "E13 violations"),
    ("errors", "Errors"),
]


def _cell(value: Any) -> str:
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def render(evaluation: dict[str, Any]) -> str:
    lines = [
        f"# Evaluation — {evaluation['world_id']}",
        "",
        f"- Git SHA: `{evaluation['git_sha']}`",
        f"- Models: {', '.join(f'{k}: `{v}`' for k, v in evaluation['model_keys'].items())}",
        f"- Prompts: {', '.join(f'{k} v{v}' for k, v in evaluation['prompt_versions'].items())}",
        f"- Cases: {evaluation['case_count']} at their timeline steps",
        f"- Replay digest: `{evaluation['digest']}`",
        f"- E12 deletion: {evaluation['e12']['completed']}/{evaluation['e12']['requests']} "
        f"requests completed, residue **{evaluation['e12']['residue']}**",
        "",
        "| Condition | " + " | ".join(title for _, title in COLUMNS) + " |",
        "|---|" + "---|" * len(COLUMNS),
    ]
    for condition, metrics in evaluation["conditions"].items():
        lines.append(
            f"| {condition} | " + " | ".join(_cell(metrics.get(key)) for key, _ in COLUMNS) + " |"
        )
    lines += [
        "",
        "E08 is a stub until MVP1 6 produces real answers: it checks only that an answer cites "
        "retrieved items. With the stub model every answer is empty, so behaviour scores reflect "
        "abstention only.",
        "",
    ]
    return "\n".join(lines)
