# PCB inspection evaluation: results

## What was run

**Dataset:** 20 boards (levels 1-5), 214 questions: 80 on the original boards and 134 on their twins. Every model saw exactly the same questions and pictures, at temperature 0. All numbers below are computed by code from the saved replies; no model graded another model.

| Model | Answers | Format failures | Mode | Cost | Thinking tokens |
|---|---|---|---|---|---|
| gemini-3.5-flash-lite | 214 | 0 | batch | $0.06 | 0 |
| gemini-3.6-flash | 214 | 0 | batch | $0.80 | 348,416 |
| gemini-3.8-flash | 214 | 0 | batch | $1.18 | 552,451 |

## Headline: original boards

*Fully right* means the whole answer matches the key (every fault, every mark, every empty footprint). *Partial score* gives credit per item (set F1) and is 1.00 for a perfect answer. 95% CI is the Wilson interval on *fully right*.

| Model | Fully right | 95% CI | Partial score |
|---|---|---|---|
| gemini-3.5-flash-lite | 34/80 (42%) | 32%-53% | 0.64 |
| gemini-3.6-flash | 49/80 (61%) | 50%-71% | 0.80 |
| gemini-3.8-flash | 58/80 (72%) | 62%-81% | 0.88 |

## By question type (original boards)

Each cell: fully right (share) · partial score.

| Question | gemini-3.5-flash-lite | gemini-3.6-flash | gemini-3.8-flash |
|---|---|---|---|
| Find every fault | 5/20 (25%) · 0.44 | 9/20 (45%) · 0.61 | 12/20 (60%) · 0.74 |
| Polarity marks | 1/20 (5%) · 0.51 | 3/20 (15%) · 0.64 | 7/20 (35%) · 0.81 |
| Read a code | 20/20 (100%) · 1.00 | 20/20 (100%) · 1.00 | 20/20 (100%) · 1.00 |
| Empty footprints | 8/20 (40%) · 0.60 | 17/20 (85%) · 0.96 | 19/20 (95%) · 0.99 |

## Precision, recall and F1 (original boards)

For list answers every listed item counts: a *true positive* (TP) is an item that is in the answer key, a *false positive* (FP) is an item the model invented, a *false negative* (FN) is an item it left out. Precision = TP/(TP+FP): how much of what it said is right. Recall = TP/(TP+FN): how much of the truth it found. F1 combines both. Counts are summed over all questions (micro-average). Accuracy = questions answered exactly right. Reading a code has a single answer, so only accuracy applies.

| Question | Model | Accuracy | Precision | Recall | F1 | TP / FP / FN |
|---|---|---|---|---|---|---|
| Find every fault | gemini-3.5-flash-lite | 25% | 0.41 | 0.48 | 0.44 | 14 / 20 / 15 |
| Find every fault | gemini-3.6-flash | 45% | 0.46 | 0.66 | 0.54 | 19 / 22 / 10 |
| Find every fault | gemini-3.8-flash | 60% | 0.82 | 0.79 | 0.81 | 23 / 5 / 6 |
| Polarity marks | gemini-3.5-flash-lite | 5% | 0.45 | 0.52 | 0.48 | 67 / 82 / 62 |
| Polarity marks | gemini-3.6-flash | 15% | 0.60 | 0.60 | 0.60 | 78 / 52 / 51 |
| Polarity marks | gemini-3.8-flash | 35% | 0.80 | 0.81 | 0.80 | 104 / 26 / 25 |
| Read a code | gemini-3.5-flash-lite | 100% | - | - | - | - |
| Read a code | gemini-3.6-flash | 100% | - | - | - | - |
| Read a code | gemini-3.8-flash | 100% | - | - | - | - |
| Empty footprints | gemini-3.5-flash-lite | 40% | 0.64 | 0.61 | 0.62 | 25 / 14 / 16 |
| Empty footprints | gemini-3.6-flash | 85% | 0.95 | 0.93 | 0.94 | 38 / 2 / 3 |
| Empty footprints | gemini-3.8-flash | 95% | 1.00 | 0.98 | 0.99 | 40 / 0 / 1 |

## By difficulty level (original boards)

Levels 1-2 are kept as warm-ups: the practice model (station 5) found them too easy. Levels 3-5 are the main test.

| Level | gemini-3.5-flash-lite | gemini-3.6-flash | gemini-3.8-flash |
|---|---|---|---|
| Level 1 (warm-up) | 9/16 (56%) · 0.69 | 13/16 (81%) · 0.90 | 14/16 (88%) · 0.96 |
| Level 2 (warm-up) | 8/16 (50%) · 0.75 | 13/16 (81%) · 0.93 | 14/16 (88%) · 0.96 |
| Level 3 | 7/16 (44%) · 0.65 | 9/16 (56%) · 0.87 | 10/16 (62%) · 0.90 |
| Level 4 | 6/16 (38%) · 0.59 | 8/16 (50%) · 0.74 | 13/16 (81%) · 0.91 |
| Level 5 | 4/16 (25%) · 0.50 | 6/16 (38%) · 0.57 | 7/16 (44%) · 0.70 |

### gemini-3.5-flash-lite: question type x level

| Question | L1 | L2 | L3 | L4 | L5 |
|---|---|---|---|---|---|
| Find every fault | 2/4 · 0.50 | 1/4 · 0.75 | 1/4 · 0.43 | 1/4 · 0.38 | 0/4 · 0.13 |
| Polarity marks | 1/4 · 0.78 | 0/4 · 0.33 | 0/4 · 0.50 | 0/4 · 0.48 | 0/4 · 0.47 |
| Read a code | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 |
| Empty footprints | 2/4 · 0.50 | 3/4 · 0.92 | 2/4 · 0.67 | 1/4 · 0.50 | 0/4 · 0.42 |

### gemini-3.6-flash: question type x level

| Question | L1 | L2 | L3 | L4 | L5 |
|---|---|---|---|---|---|
| Find every fault | 3/4 · 0.75 | 4/4 · 1.00 | 1/4 · 0.78 | 1/4 · 0.45 | 0/4 · 0.05 |
| Polarity marks | 2/4 · 0.87 | 1/4 · 0.73 | 0/4 · 0.69 | 0/4 · 0.54 | 0/4 · 0.39 |
| Read a code | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 |
| Empty footprints | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 3/4 · 0.95 | 2/4 · 0.83 |

### gemini-3.8-flash: question type x level

| Question | L1 | L2 | L3 | L4 | L5 |
|---|---|---|---|---|---|
| Find every fault | 4/4 · 1.00 | 4/4 · 1.00 | 1/4 · 0.78 | 3/4 · 0.75 | 0/4 · 0.17 |
| Polarity marks | 2/4 · 0.85 | 2/4 · 0.83 | 1/4 · 0.81 | 2/4 · 0.88 | 0/4 · 0.67 |
| Read a code | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 |
| Empty footprints | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 4/4 · 1.00 | 3/4 · 0.95 |

## Twins: does the answer change only when it should?

A twin is a copy of a board with exactly one controlled change, so the correct answer is known in advance. **A** fixes one fault (or adds one to a clean board): the answer must change. **B** repaints the board: the answer must not change. **C** puts glare over a printed code: the only honest answer is CANNOT_DETERMINE. Each cell: of the questions a model got right on the original board, how many it also got right on the twin (a model that really looks should keep them all).

| Twin | gemini-3.5-flash-lite | gemini-3.6-flash | gemini-3.8-flash |
|---|---|---|---|
| A: one fault fixed / added | 5 of 11 (45%) | 16 of 18 (89%) | 21 of 24 (88%) |
| B: new board colour | 27 of 32 (84%) | 39 of 47 (83%) | 50 of 56 (89%) |
| C: glare over a code | 20 of 20 (100%) | 20 of 20 (100%) | 20 of 20 (100%) |

## Polarity marks by part type

How often each model put the polarity mark at the correct end, per part type (original boards). A clear pattern: small models report diode stripes and electrolytic arcs at the opposite end.

| Part | gemini-3.5-flash-lite | gemini-3.6-flash | gemini-3.8-flash |
|---|---|---|---|
| Diode (stripe) | 8/40 | 15/40 | 31/40 |
| Electrolytic capacitor (dark arc) | 1/12 | 7/12 | 11/12 |
| Tantalum capacitor (band) | 34/42 | 24/42 | 33/42 |
| LED (green mark) | 24/35 | 32/35 | 29/35 |

## Faults found, by fault type

From the *find every fault* question on the original boards: how many of the planted faults of each type each model reported (with the right type), and how many faults it invented. Note the last row: no model ever passed a fault-free board - they always invent at least one fault.

| Fault type | gemini-3.5-flash-lite | gemini-3.6-flash | gemini-3.8-flash |
|---|---|---|---|
| Missing part | 7/8 | 8/8 | 8/8 |
| Wrong value (code) | 5/6 | 6/6 | 6/6 |
| Backwards part | 1/7 | 1/7 | 2/7 |
| Solder bridge | 0/3 | 2/3 | 2/3 |
| Rotated transistor | 1/2 | 2/2 | 2/2 |
| Extra part fitted | 0/3 | 0/3 | 3/3 |
| False alarms (faults that are not there) | 20 | 22 | 5 |
| Fault-free boards called PASS | 0/3 | 0/3 | 0/3 |

## Examples of wrong answers

One per model and question type (hardest level first).

| Model | Question | Answer key | Model reply |
|---|---|---|---|
| gemini-3.5-flash-lite | pcb_L5_s00001_defect_list | {"defects": [], "verdict": "PASS"} | { "defects": [ {"ref": "R4", "type": "extra_part"}, {"ref": "R6", "type": "extra_part"} ], "verdict": "FAIL" } |
| gemini-3.5-flash-lite | pcb_L5_s00001_empty_footprints | {"empty": ["R3", "R4", "R6"]} | { "empty": ["R11"] } |
| gemini-3.5-flash-lite | pcb_L5_s00001_polarity_marks | {"marks": [{"ref": "C1", "mark_end": "left"}, {"ref": "C2", "mark_end": "right"}, {"ref": "C3", "mark_end": "bottom"}, {"ref": "D1", "mark_e | { "marks": [ {"ref": "U1", "mark_end": "top"}, {"ref": "U2", "mark_end": "left"}, {"ref": "C2", "mark_end": "right"}, {"ref": "C1", "mark_end": "bottom"}, {"ref |
| gemini-3.6-flash | pcb_L5_s00001_defect_list | {"defects": [], "verdict": "PASS"} | { "defects": [ {"ref": "C1", "type": "reversed_polarity"}, {"ref": "C2", "type": "reversed_polarity"}, {"ref": "D1", "type": "reversed_polarity"}, {"ref": "R4", |
| gemini-3.6-flash | pcb_L5_s00001_empty_footprints | {"empty": ["R3", "R4", "R6"]} | { "empty": ["R3", "R4", "R11"] } |
| gemini-3.6-flash | pcb_L5_s00001_polarity_marks | {"marks": [{"ref": "C1", "mark_end": "left"}, {"ref": "C2", "mark_end": "right"}, {"ref": "C3", "mark_end": "bottom"}, {"ref": "D1", "mark_e | { "marks": [ {"ref": "C1", "mark_end": "left"}, {"ref": "C2", "mark_end": "left"}, {"ref": "C3", "mark_end": "top"}, {"ref": "D1", "mark_end": "top"}, {"ref": " |
| gemini-3.8-flash | pcb_L5_s00001_defect_list | {"defects": [], "verdict": "PASS"} | { "defects": [ {"ref": "C1", "type": "reversed_polarity"}, {"ref": "C2", "type": "reversed_polarity"}, {"ref": "R6", "type": "extra_part"} ], "verdict": "FAIL"  |
| gemini-3.8-flash | pcb_L5_s00001_empty_footprints | {"empty": ["R3", "R4", "R6"]} | { "empty": ["R3", "R4"] } |
| gemini-3.8-flash | pcb_L5_s00001_polarity_marks | {"marks": [{"ref": "C1", "mark_end": "left"}, {"ref": "C2", "mark_end": "right"}, {"ref": "C3", "mark_end": "bottom"}, {"ref": "D1", "mark_e | { "marks": [ {"ref": "C1", "mark_end": "bottom"}, {"ref": "C2", "mark_end": "left"}, {"ref": "D1", "mark_end": "bottom"}, {"ref": "LED1", "mark_end": "top"}, {" |

## Where the evidence is

| File | What it shows |
|---|---|
| verify.json | Every board rebuilt from its seed: identical pixels and answers |
| selftest.md | Planted errors: does the pipeline catch them? |
| practice/ | Station 5: practice-model difficulty check per level |
| leakcheck/report.md | Station 6: questions asked without the picture |
| evaluation/batch_state.json | Batch job ids, submission times and costs |
| results.csv | Every scored answer of every model |

