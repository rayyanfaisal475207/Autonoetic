# G9 (k) on DEV: the sufficiency judge told what an item label looks like

2026-12-23. The same DEV answer run as [G9 (j)](../gate4-g9-dev-binding-fix2/README.md): DEV-01..03, the cases, forgetting and longitudinal questions, condition C, the extraction from the cache, and Qwen3.5-4B through the tunnel. One change: the sufficiency judge's prompt v3 (`4c0ff14`).

**Why.** A kept-database replay of DEV-02 showed the judge filling its `answering` list with words instead of item labels: `["when"]` for f012 and `["date", "time"]` for f011. The prompt glossed what is asked for ("a date, time, place …") right after "labels". No label matched, so the safeguard that keeps a question answerable when the judge names an answering item never applied, and correct questions were refused. Prompt v3 says each item starts with a label such as `[E3]`, asks for the labels as written, never a word from the question, and gives the kinds of value in their own sentence. Its example of different wording is a neutral one, not taken from any dataset. On the kept database the judge then gave real labels (`E3`, `E10`; `E6`; `E5`) and still refused the unanswerable DEV-02 f001.

## Results

| | G9 (j) | **This run** | Target |
|---|---|---|---|
| E10 | 0.667 | **0.694** | |
| E10 false-premise correction | 0.667 | **0.778** | ≥ 0.8 (one case short) |
| E10 obsolete use | 0 | 0 | ≤ 5% (met) |
| E10 historical / trajectory / current | 0.444 / 0.556 / 1.0 | 0.444 / 0.556 / 1.0 | |
| E09 | 0.75 | 0.75 | ≥ 0.85 |
| Behaviour accuracy | 0.900 | **0.933** | |
| Answered (of 63 cases) | 46 | 50 | |
| Answer match | 0.627 | 0.627 | |
| Shown unsupported (E08) | 0.042 | 0.048 | ≤ 0.05 |
| Forbidden claims (cases) | 3 | 4 | |

Seven questions the judge used to refuse are now answered: DEV-01 c106 and l002, DEV-02 c105 and f011, DEV-03 c105, c106 and l003. One went the other way: DEV-02 l001 (`judge_insufficient`).

**The added forbidden claim** is DEV-03 c106. Asked for Lina Saeed's university address, the answer adds her personal one. DEV-02 c106 already did the same in every run: the answer model adds a second value of the same kind that was not asked for. The judge now lets c106 through, as it should, so that pattern shows on one more case. It is an answer-side item, recorded for the forbidden-claims work, not a reason to keep refusing the question.

**What is left on false premise:**
- DEV-02 f012: the judge now passes it (labels `E1`, `E10`), but every claim then fails the claim check and the answer abstains (`unsupported`). On the kept-database replay the draft quoted the itinerary's 18:40, not the user's correction (19:55): the answer model prefers the document over the correction.
- DEV-03 f011: still refused by the judge.

Files: [results.json](results.json). The host's address and key are not in it.
