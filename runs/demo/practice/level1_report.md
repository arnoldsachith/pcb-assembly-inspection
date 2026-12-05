# Station 5 - practice run, level 1

- Practice model: `gemini/gemini-3.1-flash-lite`
- Boards: pcb_L1_s00001, pcb_L1_s00002, pcb_L1_s00003, pcb_L1_s00004
- Questions answered: 16 of 16; right: 9
- Cost of this run: $0.0000
- **Verdict: TOO EASY - the practice model got 56% right (more than 50%): raise the level**

| Question type | Right | Asked |
|---|---|---|
| defect_list | 2 | 4 |
| empty_footprints | 3 | 4 |
| polarity_marks | 0 | 4 |
| resistor_marking | 4 | 4 |

| Question | Result | Answer key | Practice model reply |
|---|---|---|---|
| pcb_L1_s00001_defect_list | wrong | `{"defects": [{"ref": "D1", "type": "reversed_polarity"}], "verdict": "FAIL"}` | { "defects": [ {"ref": "R6", "type": "missing"} ], "verdict": "FAIL" } |
| pcb_L1_s00001_polarity_marks | wrong | `{"marks": [{"ref": "C1", "mark_end": "bottom"}, {"ref": "D1", "mark_end": "top"}, {"ref": "LED1", "mark_end": "top"}]}` | { "marks": [ {"ref": "D1", "mark_end": "bottom"}, {"ref": "LED1", "mark_end": "top"}, {"ref": "C1", "mark_end": "bottom"} ] } |
| pcb_L1_s00001_resistor_marking_R1 | right | `{"ref": "R1", "marking": "392"}` | { "ref": "R1", "marking": "392" } |
| pcb_L1_s00001_empty_footprints | right | `{"empty": ["R6"]}` | { "empty": ["R6"] } |
| pcb_L1_s00002_defect_list | right | `{"defects": [{"ref": "D2", "type": "missing"}], "verdict": "FAIL"}` | { "defects": [ {"ref": "D2", "type": "missing"} ], "verdict": "FAIL" } |
| pcb_L1_s00002_polarity_marks | wrong | `{"marks": [{"ref": "C1", "mark_end": "right"}, {"ref": "D1", "mark_end": "right"}, {"ref": "LED1", "mark_end": "top"}]}` | { "marks": [ {"ref": "C1", "mark_end": "right"}, {"ref": "LED1", "mark_end": "top"}, {"ref": "D1", "mark_end": "right"}, {"ref": "D2", "mark_end": "right"} ] } |
| pcb_L1_s00002_resistor_marking_R2 | right | `{"ref": "R2", "marking": "274"}` | { "ref": "R2", "marking": "274" } |
| pcb_L1_s00002_empty_footprints | right | `{"empty": ["D2", "R1"]}` | { "empty": ["R1", "D2"] } |
| pcb_L1_s00003_defect_list | right | `{"defects": [{"ref": "R5", "type": "missing"}], "verdict": "FAIL"}` | { "defects": [ {"ref": "R5", "type": "missing"} ], "verdict": "FAIL" } |
| pcb_L1_s00003_polarity_marks | wrong | `{"marks": [{"ref": "C1", "mark_end": "bottom"}, {"ref": "D1", "mark_end": "right"}, {"ref": "LED1", "mark_end": "top"}, {"ref": "LED2", "mark_end": "top"}]}` | { "marks": [ {"ref": "LED2", "mark_end": "top"}, {"ref": "C1", "mark_end": "bottom"}, {"ref": "D1", "mark_end": "left"}, {"ref": "LED1", "mark_end": "top"} ] } |
| pcb_L1_s00003_resistor_marking_R1 | right | `{"ref": "R1", "marking": "181"}` | { "ref": "R1", "marking": "181" } |
| pcb_L1_s00003_empty_footprints | right | `{"empty": ["R3", "R5"]}` | { "empty": ["R5", "R3"] } |
| pcb_L1_s00004_defect_list | wrong | `{"defects": [{"ref": "C2", "type": "reversed_polarity"}], "verdict": "FAIL"}` | { "defects": [ {"ref": "D1", "type": "reversed_polarity"} ], "verdict": "FAIL" } |
| pcb_L1_s00004_polarity_marks | wrong | `{"marks": [{"ref": "C1", "mark_end": "bottom"}, {"ref": "C2", "mark_end": "top"}, {"ref": "D1", "mark_end": "bottom"}, {"ref": "LED1", "mark_end": "left"}, {"ref": "LED2", "mark_end": "left"}]}` | { "marks": [ {"ref": "C1", "mark_end": "bottom"}, {"ref": "LED1", "mark_end": "left"}, {"ref": "LED2", "mark_end": "left"}, {"ref": "D1", "mark_end": "top"}, {" |
| pcb_L1_s00004_resistor_marking_R2 | right | `{"ref": "R2", "marking": "471"}` | { "ref": "R2", "marking": "471" } |
| pcb_L1_s00004_empty_footprints | wrong | `{"empty": ["R4"]}` | { "empty": ["LED1", "LED2", "R4"] } |
