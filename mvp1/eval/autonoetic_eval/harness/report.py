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
    ("answered", "Answered"),
    ("e08_grounded_rate", "E08 grounded"),
    ("e08_unsupported_rate", "E08 unsupported"),
    ("citation_accuracy", "Citation accuracy"),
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
        "E08 grounded is the share of the first draft's claims that passed grounding; citation "
        "accuracy is the share of cited items that are gold evidence. With the stub model the "
        "service abstains, so these are empty; a scripted model tests the harness, not a model.",
        "",
    ]
    return "\n".join(lines)
