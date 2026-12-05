# Validation evidence

Each claim below comes with the number behind it and the file that proves it. All files are in this folder (copied from the run folder) and can be regenerated with the commands shown.

## 1. The answer keys are right

- **Rebuilt from seed:** 20 boards regenerated from their seeds; 0 differences in pictures or answers (`verify.json`, `python -m vtf verify`).
- **Answer key vs scorer:** 214/214 answer keys score as fully correct when fed back to the scorer.
- **Independent pixel checker:** every board and every twin is re-inspected from its pixels by separate code that never reads the planted-fault list. Boards rejected: 0. Twins made: 59 of 60; skipped because the checker could not confirm them: 1 (pcb_L3_s00002 B).

**Planted-fault self-test** (`selftest.md`, `python -m vtf selftest`): we break things on purpose and check that the pipeline notices.

| What we planted | Caught |
|---|---|
| Deliberately wrong answers are marked wrong by the scorer | 238/238 (100%) |
| A fault drawn in the picture but missing from the answer key is caught | 24/24 (100%) |
| A fault in the answer key that is not drawn in the picture is caught | 23/23 (100%) |
| A fault listed with the wrong type in the answer key is caught | 23/23 (100%) |

## 2. Same seed, same result, on any machine

| Machine | Python | NumPy | Pillow | Dataset hash | Pictures hash | Report hash |
|---|---|---|---|---|---|---|
| cloud workspace (Linux-6.18.44-fc-v1157-x86_64-with-glibc) | 3.13.18 | 2.5.3 | 12.3.0 | `ec81e13e9b0d` | `1517ff4d8a4b` | `cffaaa00b7d6` |
| team laptop (Linux VM) (Linux-6.8.0-149-generic-x86_64-with-glib) | 3.10.12 | 2.2.6 | 12.3.0 | `ec81e13e9b0d` | `1517ff4d8a4b` | `cffaaa00b7d6` |

**Identical on all machines.** (`machines.jsonl`, `python -m vtf evidence --record-machine NAME`)

## 3. The questions need the picture (station 6)

The practice model answered every original question with the picture removed: **NO LEAKS - none of the 80 questions could be answered without the picture**. Average partial score without the picture: 0.00 for every question type (`leakcheck/report.md`, `python -m vtf leakcheck`).

## 4. Difficulty is calibrated against a practice model (station 5)

A cheap model that is never evaluated (Gemini 3.1 Flash-Lite) answers 4 boards per level. A level is *hard enough* when it gets at most 50% right. Levels 1-2 are kept as warm-ups.

| Level | Practice model verdict |
|---|---|
| 1 | TOO EASY - the practice model got 56% right (more than 50%): raise the level |
| 2 | TOO EASY - the practice model got 56% right (more than 50%): raise the level |
| 3 | HARD ENOUGH - the practice model got 31% right (at most 50%): keep this level |
| 4 | HARD ENOUGH - the practice model got 38% right (at most 50%): keep this level |
| 5 | HARD ENOUGH - the practice model got 25% right (at most 50%): keep this level |

Cost of all practice runs: $0.0376 (80 answers). Files: `practice/`.

## 5. The evaluation (station 8)

| Model | Batch job | Submitted | Answers | Failed | Cost (batch price) |
|---|---|---|---|---|---|
| gemini/gemini-3.5-flash-lite | `batches/8w00940uswlw10v0v21a0npxtpcdktinyvs5` | 2026-12-02 09:57:32 | 214 | 0 | $0.06 |
| gemini/gemini-3.8-flash | `batches/q8ih5jst9kf893klyrxa16jbhk8xa9bw56qa` | 2026-12-02 10:11:05 | 214 | 0 | $1.18 |
| gemini/gemini-3.6-flash | `batches/zdcsxkqn2lqo2006aet2ckpwjtzfay9krfjt` | 2026-12-02 10:28:53 | 214 | 0 | $0.80 |

Full results: `report.md` / `report.html` (rebuild free with `python -m vtf report`), every scored answer: `results.csv`, job ids: `evaluation_batch_jobs.json`.

## 6. Automated tests

```
Run on 2026-12-02 - Python 3.13.18 - pytest 9.1.1
test_markings_decode PASSED
test_board_generates_and_self_scores PASSED
test_determinism PASSED
test_scorer_separates_format_from_content PASSED
test_selftest_catches_everything PASSED
test_twins_are_built_and_self_score PASSED
test_practice_with_fake_gemini PASSED
test_leakcheck_sends_no_pictures PASSED
test_gemini_batch_submit_and_fetch PASSED
============================== 9 passed in 8.68s ===============================
```

