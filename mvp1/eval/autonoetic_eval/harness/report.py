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
    ("e08_shown_unsupported_rate", "E08 unsupported shown"),
    ("citation_accuracy", "Citation accuracy"),
    ("e13_violations", "E13 violations"),
    ("errors", "Errors"),
]
COST_COLUMNS = [
    ("e26_latency_ms_p50", "E26 p50 ms"),
    ("e26_latency_ms_p95", "E26 p95 ms"),
    ("e26_retrieval_ms_p95", "E26 retrieval p95 ms"),
    ("e26_first_token_ms_p95", "E26 first token p95 ms"),
    ("e26_api_ms_p95", "E26 API p95 ms"),
    ("e28_model_calls", "E28 model calls"),
    ("e28_tokens", "E28 tokens"),
    ("e28_cost_usd", "E28 cost (USD)"),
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
        "| Condition | " + " | ".join(title for _, title in COST_COLUMNS) + " |",
        "|---|" + "---|" * len(COST_COLUMNS),
    ]
    for condition, metrics in evaluation["conditions"].items():
        lines.append(
            f"| {condition} | "
            + " | ".join(_cell(metrics.get(key)) for key, _ in COST_COLUMNS)
            + " |"
        )
    replay_usage = evaluation.get("replay_usage") or {}
    lines += [
        "",
        f"Replay (extraction and embeddings): {replay_usage.get('calls', 0)} model calls, "
        f"cost USD {float(replay_usage.get('cost_usd', 0.0)):.6f}. E26 is the API time to answer "
        "one question end to end; E28 counts the gateway calls made while answering.",
    ]
    lines += [
        "",
        "E08 grounded is the share of the first draft's claims that passed grounding, and E08 "
        "unsupported the share that did not (first drafts). E08 unsupported shown is the share "
        "of claims in the answers shown to the user that the gold marks unsupported (every claim "
        "of an answer the case says must not be given, and each forbidden claim stated; values "
        "the gold does not name are not counted). Citation accuracy is the share of cited items "
        "that are gold evidence. With the stub model the service abstains, so these are empty; a "
        "scripted model tests the harness, not a model.",
        "",
    ]
    return "\n".join(lines)
