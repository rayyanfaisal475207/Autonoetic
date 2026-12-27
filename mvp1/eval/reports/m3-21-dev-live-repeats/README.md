# M3-21: claim F1 on DEV, live, three runs per setting

2026-12-27. Live extraction runs of DEV-01..03 at `8a85f88` plus the two trial steps of this branch, through the model PC (Qwen3.5-4B `qwen3.5:4b` `d8b0f5e9760c`, temperature 0, seed 42, `num_ctx` 16384, thinking off; Ollama 0.40.21, flash attention on, KV cache `q8_0`, both unchanged since 2026-12-10). Each setting ran three times per world; the trial steps are replays of those runs' drafts (no model call).

    python -m autonoetic_eval.extraction_eval <world> --out <file>              # live
    python -m autonoetic_eval.extraction_eval <world> --replay <file> --out ... # steps

## Why

[G13](../gate4-g13-dev03-status/README.md) measured claim F1 by replaying saved drafts: DEV-01 from 2026-12-12, DEV-03 from 2026-12-23. A live run today, same model and settings, gave DEV-01 0.736 against G13's 0.831. Two DEV-01 runs minutes apart then gave different drafts for 14 of 33 documents (0.736 and 0.764). So one run cannot show a gain, and today's product is not where G13 put it.

## Results

| Claim F1, mean of 3 [lowest–highest] | DEV-01 | DEV-02 | DEV-03 |
|---|---|---|---|
| G13 (one saved run, replayed) | 0.831 | 0.743 | 0.756 |
| **A: today's default** (value pass off) | **0.721** [0.663–0.764] | **0.697** (all 3 equal) | **0.748** (all 3 equal) |
| B: A + `objects` | 0.736 [0.686–0.764] | 0.697 | 0.748 |
| C: value pass on | 0.718 [0.684–0.771] | 0.736 [0.723–0.742] | 0.765 (all 3 equal) |
| **D: value pass on + `values` + `objects`** | **0.744** [0.705–0.798] | **0.748** [0.735–0.754] | **0.765** (all 3 equal) |
| Target (QUAL-05) | ≥ 0.75 | ≥ 0.75 | ≥ 0.75 |

- **Run-to-run variation is in DEV-01 only.** DEV-02 and DEV-03 gave the same drafts three times with the value pass off, and DEV-03 also with it on.
- **D is above A on every world:** +0.023 on DEV-01 (inside its spread), +0.051 on DEV-02 and +0.017 on DEV-03 (both beyond any spread measured). Precision falls (0.83 to 0.76 on DEV-01) and recall rises (0.64 to 0.73).
- **The value pass alone (C) loses on DEV-01;** the `values` step removes most of the false topics it adds (tasks, and sentences about a person).
- **No setting meets the target on all three worlds.** D is at it on DEV-02 and DEV-03 and 0.006 under it on DEV-01.
- **Cost:** the value pass is one more call per batch: 1.35× input and 1.6–1.7× output tokens; about 70% longer per world (7.5–10 min against 4.5–5 min).

## The trial steps (off by default, `AUTONOETIC_EXTRACTION_STEPS`)

- **`values`:** a word claim whose value is a commitment's own description (a task, not a topic), or a `topic_of` that opens with a person's name and goes on (a role statement), is dropped. A value that is only a name is kept for the roles step ("Sponsor: Grace Liu"). Loses no correct claim in any run.
- **`objects`:** a `member_of`, `works_on` or `supervised_by` the model gave with no other party takes the one its quote names ("Group members: A, B and C" gives three claims). Changes nothing on the saved drafts; finds back up to 3 claims per DEV-01 run.

## For the team

The value pass was turned off on 2026-12-12 (MC8: −0.019 on DEV and 50–80% more extraction time). Measured live and three times, setting D is better on all three DEV worlds. Adopting it reverses MC8. G13's "DEV-03 met" was a replay of one run; the live number for A on DEV-03 is 0.748.

Files: [summary.json](summary.json). Synthetic data only (ADR 004); no address or key.
