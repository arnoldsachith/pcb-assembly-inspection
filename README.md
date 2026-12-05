# PCB Visual Task Factory

**Team Vidyashilp_Tech_Explorers · Innodata AI Hackathon · Track 2 (Visual Task Factory)**

Code draws printed-circuit-board assemblies, builds real assembly faults into them, writes questions whose
answers are known in advance, proves every answer again from the pixels, and then measures how well
multimodal AI models can inspect the boards. **No AI model ever writes a question, an answer or a mark.**

Why PCBs: every phone, car, medical device and server runs on circuit boards, and a single backwards part is
enough for a recall (ASUS, 2022: one reversed capacitor, about 10,000 motherboards recalled, CPSC fire hazard).
Factory inspection machines (AOI) raise mostly false alarms, so manufacturers want AI to re-check boards. This
factory decides which AI models can be trusted to do that.

<table>
<tr>
<td width="50%"><img src="runs/demo/images/pcb_L3_s00003_ref.png" alt="Golden reference board"></td>
<td width="50%"><img src="runs/demo/images/pcb_L3_s00003_ins.png" alt="Board to inspect with three built-in faults"></td>
</tr>
<tr>
<td align="center"><b>Golden board</b> (reference)</td>
<td align="center"><b>Board to inspect</b>: C2 mounted backwards, Q1 rotated, solder bridge on U1</td>
</tr>
</table>

*Both pictures are drawn by code from one seed number. These are the exact images the AI models receive.*

---

## Quick start: reproduce every result without an API key

Everything below runs offline. The saved AI answers are included (`runs/demo/cache/`), so the reports and metrics
rebuild exactly, at zero cost.

**With Docker**

```bash
docker build -t vtf .
docker run --rm vtf                                    # offline smoke run: generate, verify, self-test
docker run --rm vtf python -m vtf report --out runs/demo   # rebuild the evaluation report from saved answers
```

**With Python 3.10 or newer**

```bash
pip install -r requirements.txt

python -m vtf generate --levels 1,2,3,4,5 --boards 4 --seed 1 --out runs/check   # stations 1-4 and 7: 20 boards, 214 questions
python -m vtf verify   --out runs/demo        # rebuild all 20 boards from their seeds: identical pictures and answers?
python -m vtf selftest --n 24 --out runs/demo  # plant mistakes on purpose: are they all caught?
python -m vtf report      --out runs/demo     # station 9: report.md / report.html / results.csv
python -m vtf performance --out runs/demo     # print-ready performance report (open, Ctrl+P to save as PDF)
python -m vtf evidence    --out runs/demo     # collect the validation evidence into runs/demo/evidence/INDEX.md
python -m pytest -q                            # 11 automated tests
```

`runs/check/tasks.jsonl` comes out byte-identical to `runs/demo/tasks.jsonl`
(MD5 `ec81e13e9b0d281dde1b7b3cbcd508f1`) on any machine.

## Re-running the AI parts (needs a Gemini API key)

Set the key as an environment variable; it is never written to any file.

```bash
set GEMINI_API_KEY=...            # Windows CMD   (Linux/macOS: export GEMINI_API_KEY=...)

python -m vtf practice  --out runs/demo --level 3 --boards 4 --budget 0.50   # station 5: difficulty check
python -m vtf leakcheck --out runs/demo --budget 0.50                        # station 6: answer without the picture?
python -m vtf evaluate-submit --out runs/demo --model gemini/gemini-3.8-flash   # station 8: start a batch job (half price)
python -m vtf evaluate-fetch  --out runs/demo --model gemini/gemini-3.8-flash   # later: download the answers
python -m vtf report --out runs/demo
```

Answers are cached by model, prompt and picture, so re-running never pays twice. `python -m vtf eval` also
evaluates any OpenRouter model directly (key: `OPENROUTER_API_KEY`).

---

## How it works: nine stations

![The nine stations of the PCB Visual Task Factory](docs/images/pipeline_flow.png)

*Green stations are plain code; red stations call an AI model. A board loops back to station 1 if the pixel check disagrees, the level is too easy, or a question can be answered without the picture.*

| # | Station | What happens | Who does it |
|---|---|---|---|
| 1 | Blueprint | A seed (0 to 100,000) and a level (1-5) fix every part, value, printed code and built-in fault | code |
| 2 | Draw | The golden board and the board to inspect are drawn from the blueprint (3x supersampled, bundled fonts) | code |
| 3 | Questions | Four question types; answer keys are copied from the blueprint; every answer has a fixed JSON form | code |
| 4 | Pixel check | A second program re-finds every fault from the pixels alone; any disagreement and the board is thrown away | code |
| 5 | Difficulty check | A low-cost practice AI answers 4 boards per level; more than 50% right means the level is too easy | practice AI |
| 6 | Leak check | The practice AI gets every question without its picture; any right answer means the question leaks a clue | practice AI |
| 7 | Twins | One-change copies: A fixes or adds a fault (answer changes), B repaints the board (answer stays), C hides a code under glare (answer becomes "can't tell") | code |
| 8 | Evaluation | The AI models answer all 214 questions, always with the picture, as Gemini batch jobs | AI models under evaluation |
| 9 | Report | Code marks every answer: accuracy, precision, recall, F1, 95% intervals, breakdowns, evidence | code |

**Question types** (answer forms are defined in `vtf/plugins/pcb_assembly/domain.json`)

| Question | Answer form |
|---|---|
| Find every fault | `{"defects": [{"ref": "D1", "type": "reversed_polarity"}], "verdict": "FAIL"}` |
| Where is every polarity mark? | `{"marks": [{"ref": "C2", "mark_end": "left"}]}` |
| What is printed on resistor R5? | `{"ref": "R5", "marking": "272"}` (or `CANNOT_DETERMINE` under glare) |
| Which footprints are empty? | `{"empty": ["R4"]}` |

**Faults:** missing part, wrong value, reversed polarity, solder bridge, rotated part, extra part.

![The six built-in fault types: golden board on the left, board to inspect on the right](docs/images/fault_types.png)

**Levels:** 12 to 34 parts and up to 3 faults per board; level 5 checks against a written parts list instead of a golden picture.
**Colours:** green, blue and red solder mask.

![The same board in green, blue and red](docs/images/board_colours.png)

<table>
<tr>
<td width="50%"><img src="runs/demo/images/pcb_L1_s00001_ins.png" alt="Level 1 board"></td>
<td width="50%"><img src="runs/demo/images/pcb_L4_s00001_ins.png" alt="Level 4 board"></td>
</tr>
<tr><td align="center"><b>Level 1</b>: 12 parts</td><td align="center"><b>Level 4</b>: 34 parts</td></tr>
</table>

**Twins** (station 7): one change per copy, so the answer must move in a known way.

<table>
<tr>
<td width="25%"><img src="docs/images/twin_0.png" alt="Original board"></td>
<td width="25%"><img src="docs/images/twin_1.png" alt="Twin A: one fault fixed"></td>
<td width="25%"><img src="docs/images/twin_2.png" alt="Twin B: board repainted"></td>
<td width="25%"><img src="docs/images/twin_3.png" alt="Twin C: glare over R5"></td>
</tr>
<tr>
<td align="center"><b>Original</b><br>red boxes: what the twins change</td>
<td align="center"><b>Twin A</b>: C2 turned round<br>answer must <b>change</b></td>
<td align="center"><b>Twin B</b>: repainted<br>answer must <b>stay the same</b></td>
<td align="center"><b>Twin C</b>: glare over R5<br>answer must be <b>"can't tell"</b></td>
</tr>
</table>

## Results (20 boards, 80 questions on the original boards, 214 with twins)

| Model | Fully right (95% CI) | Find every fault: precision / recall / F1 | Polarity marks F1 | Empty footprints F1 | Read a code | Cost |
|---|---|---|---|---|---|---|
| Gemini 3.5 Flash-Lite | 42% (32-53%) | 0.41 / 0.48 / 0.44 | 0.48 | 0.62 | 100% | $0.06 |
| Gemini 3.6 Flash | 61% (50-71%) | 0.46 / 0.66 / 0.54 | 0.60 | 0.94 | 100% | $0.80 |
| Gemini 3.8 Flash | 72% (62-81%) | 0.82 / 0.79 / 0.81 | 0.80 | 0.99 | 100% | $1.18 |

What the models get wrong:

- **Backwards parts:** every model missed 5 or 6 of the 7 reversed parts, the fault behind the ASUS recall.
- **No model passed a clean board:** all three invented at least one fault on every fault-free board (0/3 PASS).
- **Invented faults:** the two smaller models listed 20-22 faults that do not exist; the largest listed 5.
- **Polarity marks:** the smallest model placed the diode stripe correctly on only 8 of 40 diodes.
- **Twins:** repainting the board alone changed 11-17% of right answers; under glare every model honestly said "can't tell".

Full details: `runs/demo/report.md`, `runs/demo/performance_report.html` (and `.pdf`), every scored answer in
`runs/demo/results.csv`. Total AI spend for the whole project: about $2.10.

## Where judges find the evidence

| Judging criterion | Evidence | Where |
|---|---|---|
| Working, repeatable pipeline | One command per station; Docker; same seed gives the same bytes on two machines | `vtf/cli.py`, `Dockerfile`, `runs/demo/evidence/machines.jsonl` |
| Validity, with proof | Every board and twin re-confirmed by the independent pixel checker (0 boards rejected); 214/214 answer keys score correct; 308/308 planted mistakes caught; 0/80 questions answerable without the picture | `runs/demo/evidence/INDEX.md`, `verify.json`, `selftest.md`, `leakcheck/report.md` |
| Meaningful variation | 6 fault types, 5 levels, 4 question types, 3 colours, 3 twin types, any seed | `domain.json`, `runs/demo/specs/` |
| Original approach, honest limits | Two-board inspection; practice-AI difficulty tuning; twins; yes/no questions replaced after the practice AI showed they could be guessed | this file, `runs/demo/practice/` |
| Impact and clarity | Real recall stakes; blind spots measured; print-ready performance report | `runs/demo/performance_report.pdf` |

## Reuse: a new image family is one domain pack

![One domain pack plugs into the same factory](docs/images/domain_pack_factory.png)

The nine stations never mention circuit boards. A domain lives in one folder, `vtf/plugins/<name>/`:

- `domain.json`: the configuration (difficulty levels, fault types, colours, question types with their JSON answer forms, twin kinds)
- `plugin.py`: five functions the stations call: `make()` (blueprint), `draw()` (picture), `ask()` (questions and answer keys), `check()` (re-find faults from pixels), `twin()` (one-change copies)

Difficulty check, leak check, batch evaluation, scoring, metrics, reports and evidence then work unchanged.
`python -m vtf domains` lists the installed packs; a test fails if any station imports a domain directly.

## Folder layout

```
vtf/core/                   the fixed factory: blueprint/draw/check/ask order, scoring, metrics, models, batch jobs, reports
vtf/plugins/pcb_assembly/   the PCB domain pack (domain.json + plugin.py and its helpers)
docs/images/                diagrams and pictures used in this README
tests/                      automated tests (pytest)
assets/fonts/               bundled DejaVu fonts, so every machine draws identical pixels
runs/demo/                  the submitted run
  tasks.jsonl                 214 questions: prompt, pictures, answer key, seed, level, fingerprints
  images/  specs/             the pictures and the full blueprint of every board
  practice/  leakcheck/       stations 5 and 6
  evaluation/                 batch job records (station 8)
  cache/  responses.jsonl     every saved AI answer
  report.md  report.html  results.csv  performance_report.html  performance_report.pdf
  evidence/INDEX.md           every validation claim with its number and file
```

## Limitations

- The boards are clean, synthetic top-view drawings, not camera photos. A good score here does not prove a model
  works on a real line; a bad score is a strong warning.
- The pixel checker shares footprint geometry with the renderer, but never sees the list of built-in faults.
- The pass/fail rule is simple (any fault fails the board); IPC-A-610 class rules are not modelled.
- 20 boards and 80 original questions give wide confidence intervals (about ±10 points); more seeds narrow them
  at almost no cost.
- Only Gemini models were evaluated (budget); any other model can be added with `vtf eval` or a new adapter.

## Reused components, AI assistance and licence

See `REUSED.md`. The code was written with an AI coding assistant (Claude, Anthropic) and reviewed and run by the
team; no AI model draws the boards, writes the questions or sets the answers. Code licence: MIT (`LICENSE`).
