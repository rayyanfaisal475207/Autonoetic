#!/usr/bin/env python3
"""Build the result CSVs and the per-model reports from the raw evaluation output.

Standard library only. Run from the model-eval folder:

    python -I scripts/build_report.py

Reads:   eval_results/<track>/scoring_sheet.csv + blind_key.csv   (scores: human if filled in, else LLM judge)
         eval_results/<track>/<model>/answers.jsonl, run_info.json (answers, latency, GPU share)
         datasets/golden/RPWC_v2_Golden_Evaluation_Dataset.json      (question metadata)
         scripts/models.json                                         (the 12 models, in run order)
Writes:  report/results/*.csv  and  report/models/NN_<model>.md

Re-run it after the human annotators fill score_A / score_B / score_final in the scoring sheets
(and after `python -I scripts/model_eval.py summary`): every number is recomputed from the sheets.
"""
import csv
import json
import math
import os
import statistics
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # model-eval/
RES = os.path.join(ROOT, "eval_results")
OUT_CSV = os.path.join(ROOT, "report", "results")
OUT_MD = os.path.join(ROOT, "report", "models")
GOLDEN = os.path.join(ROOT, "datasets", "golden", "RPWC_v2_Golden_Evaluation_Dataset.json")
MODELS = os.path.join(HERE, "models.json")
TRACKS = ["full", "rag"]
TRACK_NAME = {"full": "Full-context track", "rag": "RAG track"}

# Why a model has no answers in a track. Taken from eval_results/RUN_LOG.md: the SKIPPED.txt files only
# carry the script's generic "prompt does not fit" text, which is wrong for the two load failures.
NOT_RUN = {
    ("qwen3:14b", "full"): "Skipped: trained context is 40,960 tokens; the full prompt needs about 53,000 (expected in the runbook).",
    ("phi4:14b", "full"): "Did not run: trained context is 16,384 tokens (too short for the full track), and Ollama's llama-server crashed on load (exit 0xc0000409).",
    ("phi4:14b", "rag"): "Did not run on this PC: Ollama's llama-server crashed on load (exit 0xc0000409) in every attempt, including a solo retry, even at num_ctx 16,384.",
    ("gemma4:26b", "full"): "Did not run on this PC: `CUDA error: out of memory` while loading at num_ctx 57,344 (two attempts, one of them on its own).",
    ("gemma4:26b", "rag"): "Did not run on this PC: `CUDA error: out of memory` while loading at num_ctx 16,384 (two attempts, one of them on its own).",
}
GPU_UNRELIABLE = {"gemma4:e4b": "Ollama reported only 0.41-0.61 GB loaded for a 6.6 GB model, so this GPU share is not reliable."}

# Short hand-written assessment of each model (based on the judge-scored results of 2026-11-27).
ASSESSMENT = json.load(open(os.path.join(HERE, "model_assessments.json"), encoding="utf-8")) \
    if os.path.exists(os.path.join(HERE, "model_assessments.json")) else {}


# ------------------------------------------------------------------ helpers
def read_jsonl(p):
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def slug(tag):
    import re
    return re.sub(r"[^A-Za-z0-9._-]+", "_", tag)


def wilson(k, n, z=1.96):
    if not n:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)


def mcnemar_exact(b, c):
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)


def pct(v, d=1):
    return "-" if v is None else f"{100 * v:.{d}f}%"


def num(v, fmt=".1f"):
    return "-" if v is None else format(v, fmt)


def acc(v):
    return sum(v) / len(v) if v else None


def pick_score(r):
    """Same rule as model_eval.py summary: score_final, else A when A == B, else the judge score."""
    if r.get("score_final", "").strip() in ("0", "1"):
        return int(r["score_final"]), "human"
    a, b = r.get("score_A", "").strip(), r.get("score_B", "").strip()
    if a in ("0", "1") and a == b:
        return int(a), "human"
    if r.get("judge_score", "").strip() in ("0", "1"):
        return int(r["judge_score"]), "judge"
    return None, "unscored"


def pctile(v, q):
    v = sorted(v)
    if not v:
        return None
    i = (len(v) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


def write_csv(name, header, rows):
    with open(os.path.join(OUT_CSV, name), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def r4(v):
    return "" if v is None else round(v, 4)


# ------------------------------------------------------------------ load
golden = json.load(open(GOLDEN, encoding="utf-8"))
QS = golden["questions"]
QBY = {q["id"]: q for q in QS}
MODEL_LIST = json.load(open(MODELS, encoding="utf-8"))["models"]
CATS = sorted({q["category"] for q in QS})
DIFFS = [d for d in ["Easy", "Medium", "Difficult", "Most Difficult"] if any(q["difficulty"] == d for q in QS)]
BEHS = sorted({q["expected_behavior"] for q in QS})
N_CAT = {c: sum(q["category"] == c for q in QS) for c in CATS}
N_DIFF = {d: sum(q["difficulty"] == d for q in QS) for d in DIFFS}
N_BEH = {b: sum(q["expected_behavior"] == b for q in QS) for b in BEHS}

data = {}  # (track) -> {tag: {...}}
for t in TRACKS:
    tdir = os.path.join(RES, t)
    scores = {}
    sheet = os.path.join(tdir, "scoring_sheet.csv")
    if os.path.exists(sheet):
        key = {r["blind_model"]: r["tag"] for r in csv.DictReader(open(os.path.join(tdir, "blind_key.csv"), encoding="utf-8-sig"))}
        for r in csv.DictReader(open(sheet, encoding="utf-8-sig")):
            s, src = pick_score(r)
            scores[(key[r["blind_model"]], r["id"])] = (s, src, r.get("judge_reason", ""))
    data[t] = {}
    for m in MODEL_LIST:
        tag = m["tag"]
        mdir = os.path.join(tdir, slug(tag))
        ans = [a for a in read_jsonl(os.path.join(mdir, "answers.jsonl")) if not a.get("error")]
        info_p = os.path.join(mdir, "run_info.json")
        info = json.load(open(info_p, encoding="utf-8")) if os.path.exists(info_p) else {}
        rows = []
        for a in ans:
            q = QBY[a["id"]]
            s, src, jr = scores.get((tag, a["id"]), (None, "unscored", ""))
            rows.append({**a, "q": q, "score": s, "src": src, "judge_reason": jr})
        data[t][tag] = {"m": m, "info": info, "rows": rows}


def stats(d):
    rows = d["rows"]
    sc = [r["score"] for r in rows if r["score"] is not None]
    if not rows:
        return None
    lat = [r["latency_s"] for r in rows]
    tps = [r["tokens_per_s"] for r in rows if r.get("tokens_per_s")]
    k, n = sum(sc), len(sc)
    lo, hi = wilson(k, n)
    sub = lambda f: acc([r["score"] for r in rows if r["score"] is not None and f(r["q"])])
    return {
        "n_answers": len(rows), "n_scored": n, "correct": k, "acc": k / n if n else None, "ci_lo": lo, "ci_hi": hi,
        "core": sub(lambda q: q["core_subset"]), "en": sub(lambda q: q["language"] == "en"),
        "ur": sub(lambda q: q["language"] == "roman_ur"),
        "lat_med": statistics.median(lat), "lat_mean": statistics.mean(lat), "lat_p90": pctile(lat, 0.9),
        "lat_max": max(lat), "tps": statistics.median(tps) if tps else None,
        "prompt_tok": statistics.median([r["prompt_tokens"] for r in rows if r.get("prompt_tokens")] or [0]),
        "out_tok": statistics.median([r["output_tokens"] for r in rows if r.get("output_tokens") is not None] or [0]),
        "cut": sum(1 for r in rows if r.get("done_reason") == "length"),
        "empty": sum(1 for r in rows if not (r.get("answer") or "").strip()),
        "human": sum(1 for r in rows if r["src"] == "human"), "judge": sum(1 for r in rows if r["src"] == "judge"),
        "unscored": sum(1 for r in rows if r["src"] == "unscored"),
        "cat": {c: sub(lambda q, c=c: q["category"] == c) for c in CATS},
        "diff": {x: sub(lambda q, x=x: q["difficulty"] == x) for x in DIFFS},
        "beh": {b: sub(lambda q, b=b: q["expected_behavior"] == b) for b in BEHS},
        "gpu": d["info"].get("gpu_percent"), "gb": d["info"].get("loaded_size_gb"),
        "ctx": (d["info"].get("options") or {}).get("num_ctx"),
    }


S = {t: {tag: stats(d) for tag, d in data[t].items()} for t in TRACKS}
for t in TRACKS:
    ran = {tag: s for tag, s in S[t].items() if s and s["acc"] is not None}
    fastest = min(s["lat_med"] for s in ran.values())
    for s in ran.values():
        s["weighted"] = 0.9 * s["acc"] + 0.1 * (fastest / s["lat_med"])
    for i, tag in enumerate(sorted(ran, key=lambda x: -ran[x]["weighted"]), 1):
        ran[tag]["rank"] = i
    for i, tag in enumerate(sorted(ran, key=lambda x: -ran[x]["acc"]), 1):
        ran[tag]["acc_rank"] = i

CHAMP = {t: min((tag for tag, s in S[t].items() if s and s.get("rank")), key=lambda x: S[t][x]["rank"]) for t in TRACKS}
NAME = {m["tag"]: m["name"] for m in MODEL_LIST}

# ------------------------------------------------------------------ CSVs
os.makedirs(OUT_CSV, exist_ok=True)
os.makedirs(OUT_MD, exist_ok=True)

# 1. status of every model in every track
rows = []
for m in MODEL_LIST:
    row = [m["tag"], m["name"], m["vram_class"], m["rank"]]
    for t in TRACKS:
        s = S[t][m["tag"]]
        row += ["ran", s["n_answers"], ""] if s else ["not run", 0, NOT_RUN.get((m["tag"], t), "no answers")]
    rows.append(row)
write_csv("model_run_status.csv", ["tag", "name", "vram_class", "predicted_rank",
                                   "full_status", "full_answers", "full_reason", "rag_status", "rag_answers", "rag_reason"], rows)

# 2. per-track summary
SUM_HDR = ["rank_weighted", "rank_accuracy", "tag", "name", "vram_class", "answers", "scored", "correct", "accuracy",
           "accuracy_ci95_low", "accuracy_ci95_high", "core_accuracy", "english_accuracy", "roman_urdu_accuracy",
           "median_latency_s", "mean_latency_s", "p90_latency_s", "max_latency_s", "median_tokens_per_s",
           "median_prompt_tokens", "median_output_tokens", "num_ctx", "loaded_gb", "gpu_percent", "gpu_note",
           "cut_answers", "empty_answers", "weighted_score", "scores_human", "scores_judge", "unscored"]
for t in TRACKS:
    ran = sorted(((tag, s) for tag, s in S[t].items() if s and s.get("rank")), key=lambda x: x[1]["rank"])
    write_csv(f"summary_{t}.csv", SUM_HDR, [[s["rank"], s["acc_rank"], tag, NAME[tag], data[t][tag]["m"]["vram_class"],
                                             s["n_answers"], s["n_scored"], s["correct"], r4(s["acc"]), r4(s["ci_lo"]), r4(s["ci_hi"]),
                                             r4(s["core"]), r4(s["en"]), r4(s["ur"]), r4(s["lat_med"]), r4(s["lat_mean"]),
                                             r4(s["lat_p90"]), r4(s["lat_max"]), r4(s["tps"]), s["prompt_tok"], s["out_tok"],
                                             s["ctx"], s["gb"], s["gpu"], GPU_UNRELIABLE.get(tag, ""), s["cut"], s["empty"],
                                             r4(s["weighted"]), s["human"], s["judge"], s["unscored"]] for tag, s in ran])

# 3. final ranking across both tracks
rows = []
for m in MODEL_LIST:
    tag = m["tag"]
    f, r = S["full"][tag], S["rag"][tag]
    both = [x["weighted"] for x in (f, r) if x and x.get("weighted") is not None]
    rows.append([tag, m["name"], m["vram_class"], m["rank"],
                 f["rank"] if f else "", r4(f["acc"]) if f else "", r4(f["weighted"]) if f else "",
                 r["rank"] if r else "", r4(r["acc"]) if r else "", r4(r["weighted"]) if r else "",
                 r4(sum(both) / len(both)) if len(both) == 2 else "",
                 (f or r or {}).get("gpu", "") if (f or r) else ""])
rows.sort(key=lambda x: (x[4] == "", x[4] if x[4] != "" else 99, x[7] if x[7] != "" else 99))
for i, row in enumerate(rows, 1):
    row.insert(0, i if row[4] != "" or row[7] != "" else "")
write_csv("final_ranking.csv", ["final_position", "tag", "name", "vram_class", "predicted_rank", "full_rank", "full_accuracy",
                                "full_weighted", "rag_rank", "rag_accuracy", "rag_weighted", "mean_weighted_both_tracks",
                                "gpu_percent_full_or_rag"], rows)

# 4. breakdowns
for t in TRACKS:
    ran = sorted((tag for tag, s in S[t].items() if s and s.get("rank")), key=lambda x: S[t][x]["rank"])
    for kind, keys, ncount in (("category", CATS, N_CAT), ("difficulty", DIFFS, N_DIFF), ("expected_behavior", BEHS, N_BEH)):
        k2 = {"category": "cat", "difficulty": "diff", "expected_behavior": "beh"}[kind]
        write_csv(f"accuracy_by_{kind}_{t}.csv", [kind, "questions"] + ran,
                  [[k, ncount[k]] + [r4(S[t][tag][k2][k]) for tag in ran] for k in keys])

# 5. every answer with its score
for t in TRACKS:
    out = []
    for m in MODEL_LIST:
        for r in data[t][m["tag"]]["rows"]:
            q = r["q"]
            out.append([t, m["tag"], m["name"], r["id"], q["category"], q["difficulty"], q["language"], q["expected_behavior"],
                        q["core_subset"], q["time_point"], q["question"], q["golden_answer"], r.get("answer", ""),
                        "" if r["score"] is None else r["score"], r["src"], r["judge_reason"], r["latency_s"],
                        r.get("prompt_tokens"), r.get("output_tokens"), r.get("tokens_per_s"), r.get("done_reason"),
                        r.get("thinking_chars")])
    write_csv(f"all_answers_{t}.csv", ["track", "tag", "name", "id", "category", "difficulty", "language", "expected_behavior",
                                       "core_subset", "time_point", "question", "golden_answer", "model_answer", "score",
                                       "score_source", "judge_reason", "latency_s", "prompt_tokens", "output_tokens",
                                       "tokens_per_s", "done_reason", "thinking_chars"], out)

# 6. champion vs every other model (paired, same 170 questions): exact McNemar test
for t in TRACKS:
    champ = CHAMP[t]
    cs = {r["id"]: r["score"] for r in data[t][champ]["rows"] if r["score"] is not None}
    out = []
    for tag, s in sorted(((x, y) for x, y in S[t].items() if y and y.get("rank") and x != champ), key=lambda z: z[1]["rank"]):
        os_ = {r["id"]: r["score"] for r in data[t][tag]["rows"] if r["score"] is not None}
        ids = sorted(set(cs) & set(os_))
        both = sum(1 for i in ids if cs[i] and os_[i]); neither = sum(1 for i in ids if not cs[i] and not os_[i])
        b = sum(1 for i in ids if cs[i] and not os_[i]); c = sum(1 for i in ids if not cs[i] and os_[i])
        p = mcnemar_exact(b, c)
        out.append([champ, tag, len(ids), both, b, c, neither, r4((b - c) / len(ids)), r4(p), "yes" if p < 0.05 else "no"])
    write_csv(f"champion_vs_others_{t}.csv", ["champion", "other_model", "paired_questions", "both_correct",
                                              "only_champion_correct", "only_other_correct", "both_wrong",
                                              "accuracy_difference", "mcnemar_exact_p", "significant_at_0.05"], out)

# 7. question difficulty for the models: how many models got each question right
for t in TRACKS:
    ran = [tag for tag, s in S[t].items() if s and s.get("rank")]
    out = []
    for q in QS:
        sc = [r["score"] for tag in ran for r in data[t][tag]["rows"] if r["id"] == q["id"] and r["score"] is not None]
        out.append([q["id"], q["category"], q["difficulty"], q["language"], q["expected_behavior"], len(sc), sum(sc),
                    r4(sum(sc) / len(sc)) if sc else ""])
    write_csv(f"per_question_solve_rate_{t}.csv", ["id", "category", "difficulty", "language", "expected_behavior",
                                                   "models_scored", "models_correct", "solve_rate"], out)


# ------------------------------------------------------------------ per-model markdown
def md_model(idx, m):
    tag = m["tag"]
    L = [f"# {m['name']} (`{tag}`)", ""]
    info = next((data[t][tag]["info"] for t in TRACKS if data[t][tag]["info"]), {})
    dg = info.get("digest", {})
    L += [f"- **Run order:** {idx} of {len(MODEL_LIST)}   **Predicted FYP rank:** {m['rank']}   **VRAM class:** {m['vram_class']}"]
    if dg:
        L += [f"- **Model:** {dg.get('parameter_size', '?')} parameters, {dg.get('quantization_level', '?')}, family `{dg.get('family', '?')}`, "
              f"trained context {info.get('trained_ctx', '?'):,} tokens, thinking = `{info.get('think')}`"]
    pos = [f"{TRACK_NAME[t]}: **#{S[t][tag]['rank']}** of {sum(1 for s in S[t].values() if s and s.get('rank'))}"
           if S[t][tag] else f"{TRACK_NAME[t]}: not run" for t in TRACKS]
    L += [f"- **Position (weighted score):** " + "; ".join(pos), ""]
    if tag in ASSESSMENT:
        L += ["## Assessment", "", ASSESSMENT[tag], ""]
    L += ["## Status per track", ""]
    for t in TRACKS:
        s = S[t][tag]
        L.append(f"- **{TRACK_NAME[t]}:** " + (f"ran, {s['n_answers']} answers, {s['n_scored']} scored "
                                                f"({s['human']} human, {s['judge']} LLM judge, {s['unscored']} unscored)."
                                                if s else NOT_RUN.get((tag, t), "no answers.")))
    L.append("")
    tr = [t for t in TRACKS if S[t][tag]]
    if not tr:
        L += ["No results: the model could not be evaluated on this PC (RTX 4060 8 GB, 31 GB RAM, Ollama 0.40.18).", ""]
        return "\n".join(L)
    hdr = "| Metric | " + " | ".join(TRACK_NAME[t] for t in tr) + " |"
    sep = "|---|" + "---|" * len(tr)
    row = lambda label, f: f"| {label} | " + " | ".join(f(S[t][tag]) for t in tr) + " |"
    L += ["## Results at a glance", "", hdr, sep,
          row("Rank by weighted score", lambda s: f"#{s['rank']}"),
          row("Rank by accuracy only", lambda s: f"#{s['acc_rank']}"),
          row("Accuracy (all 170)", lambda s: f"**{pct(s['acc'])}** ({s['correct']}/{s['n_scored']})"),
          row("95% confidence interval", lambda s: f"{pct(s['ci_lo'])} - {pct(s['ci_hi'])}"),
          row("Core subset (79)", lambda s: pct(s["core"])),
          row("English (158)", lambda s: pct(s["en"])),
          row("Roman Urdu (12)", lambda s: pct(s["ur"])),
          row("Weighted score", lambda s: num(s["weighted"], ".3f")),
          row("Median latency", lambda s: f"{num(s['lat_med'])} s"),
          row("Mean / p90 / max latency", lambda s: f"{num(s['lat_mean'])} / {num(s['lat_p90'])} / {num(s['lat_max'])} s"),
          row("Median tokens per second", lambda s: num(s["tps"])),
          row("Median prompt tokens", lambda s: f"{int(s['prompt_tok']):,}"),
          row("num_ctx used", lambda s: f"{s['ctx']:,}" if s["ctx"] else "-"),
          row("Loaded size / share on GPU", lambda s: f"{s['gb']} GB / {s['gpu']}%" + (" (unreliable)" if tag in GPU_UNRELIABLE else "")),
          row("Answers cut at 2048 tokens", lambda s: str(s["cut"])),
          row("Empty answers", lambda s: str(s["empty"])), ""]
    if tag in GPU_UNRELIABLE:
        L += [f"> GPU note: {GPU_UNRELIABLE[tag]}", ""]
    L += ["## Accuracy by category", "", "| Category | Questions | " + " | ".join(TRACK_NAME[t] for t in tr) + " |",
          "|---|---|" + "---|" * len(tr)]
    L += [f"| {c} | {N_CAT[c]} | " + " | ".join(pct(S[t][tag]["cat"][c], 0) for t in tr) + " |" for c in CATS]
    L += ["", "## Accuracy by difficulty", "", "| Difficulty | Questions | " + " | ".join(TRACK_NAME[t] for t in tr) + " |",
          "|---|---|" + "---|" * len(tr)]
    L += [f"| {d} | {N_DIFF[d]} | " + " | ".join(pct(S[t][tag]["diff"][d], 0) for t in tr) + " |" for d in DIFFS]
    L += ["", "## Accuracy by expected behaviour", "", "| Expected behaviour | Questions | " + " | ".join(TRACK_NAME[t] for t in tr) + " |",
          "|---|---|" + "---|" * len(tr)]
    L += [f"| {b} | {N_BEH[b]} | " + " | ".join(pct(S[t][tag]["beh"][b], 0) for t in tr) + " |" for b in BEHS]
    main = tr[0]
    s = S[main][tag]
    cat_sorted = sorted((c for c in CATS if N_CAT[c] >= 4 and s["cat"][c] is not None), key=lambda c: (-s["cat"][c], c))
    L += ["", f"## Strengths and weaknesses ({TRACK_NAME[main].lower()}, categories with 4+ questions)", "",
          "- **Strongest:** " + ", ".join(f"{c} ({pct(s['cat'][c], 0)})" for c in cat_sorted[:4]),
          "- **Weakest:** " + ", ".join(f"{c} ({pct(s['cat'][c], 0)})" for c in cat_sorted[::-1][:4]), ""]
    special = [r for t in tr for r in data[t][tag]["rows"] if r.get("done_reason") == "length" or not (r.get("answer") or "").strip()]
    if special:
        L += ["## Cut-off or empty answers", "", "| Track | ID | Category | Done reason | Output tokens | Thinking chars | Latency |",
              "|---|---|---|---|---|---|---|"]
        L += [f"| {r['track']} | {r['id']} | {r['q']['category']} | {r.get('done_reason')} | {r.get('output_tokens')} | "
              f"{r.get('thinking_chars')} | {r['latency_s']:.1f} s |" for r in special]
        L.append("")
    misses = [r for r in data[main][tag]["rows"] if r["score"] == 0]
    misses.sort(key=lambda r: (r["q"]["core_subset"] is False, r["id"]))
    L += [f"## Example misses ({TRACK_NAME[main].lower()}, first 5 core questions scored 0)", ""]
    clip = lambda x, n=350: (x or "").replace("\n", " ").strip()[:n] + ("..." if len((x or "").strip()) > n else "")
    for r in misses[:5]:
        L += [f"**{r['id']}** ({r['q']['category']}, {r['q']['difficulty']}, expected: {r['q']['expected_behavior']})",
              f"- Question: {clip(r['q']['question'])}", f"- Golden: {clip(r['q']['golden_answer'])}",
              f"- Model: {clip(r.get('answer')) or '(empty)'}", f"- Judge: {clip(r['judge_reason'], 250)}", ""]
    L += ["## Run details", ""]
    for t in tr:
        i = data[t][tag]["info"]
        L.append(f"- **{TRACK_NAME[t]}:** started {i.get('started')}, Ollama {i.get('ollama')}, options `{json.dumps(i.get('options'))}`, "
                 f"raw files in `eval_results/{t}/{slug(tag)}/`")
    L.append("")
    return "\n".join(L)


for old in os.listdir(OUT_MD):
    if old.endswith(".md"):
        os.remove(os.path.join(OUT_MD, old))
for i, m in enumerate(MODEL_LIST, 1):
    with open(os.path.join(OUT_MD, f"{i:02d}_{slug(m['tag'])}.md"), "w", encoding="utf-8") as f:
        f.write(md_model(i, m))

# index of the model reports
L = ["# Per-model reports", "", "One file per model, in the order the models were run. Position = rank by weighted score "
     "(0.9 x accuracy + 0.1 x speed) within each track.", "",
     "| # | Model | Full track | RAG track | Report |", "|---|---|---|---|---|"]
for i, m in enumerate(MODEL_LIST, 1):
    cell = lambda t: (f"#{S[t][m['tag']]['rank']}, {pct(S[t][m['tag']]['acc'])}" if S[t][m["tag"]] else "not run")
    L.append(f"| {i} | {m['name']} (`{m['tag']}`) | {cell('full')} | {cell('rag')} | [{i:02d}_{slug(m['tag'])}.md]({i:02d}_{slug(m['tag'])}.md) |")
with open(os.path.join(OUT_MD, "README.md"), "w", encoding="utf-8") as f:
    f.write("\n".join(L) + "\n")

print("champion (full track, weighted):", CHAMP["full"], "| rag:", CHAMP["rag"])
for t in TRACKS:
    print(f"\n{t}:")
    for tag, s in sorted(((x, y) for x, y in S[t].items() if y and y.get("rank")), key=lambda z: z[1]["rank"]):
        print(f"  #{s['rank']} {tag:16s} acc {pct(s['acc'])} [{pct(s['ci_lo'])}-{pct(s['ci_hi'])}] core {pct(s['core'])} "
              f"lat {s['lat_med']:.1f}s w {s['weighted']:.3f} diff:{','.join(pct(s['diff'][d],0) for d in DIFFS)}")
print(f"\nwrote {len(os.listdir(OUT_CSV))} CSV files to report/results/ and {len(MODEL_LIST)} model reports to report/models/")
