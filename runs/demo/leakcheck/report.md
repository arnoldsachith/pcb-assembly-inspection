# Station 6 - leak check (questions asked WITHOUT the picture)

- Practice model: `gemini/gemini-3.1-flash-lite`
- Questions: 80 answered of 80 sent
- Cost of this run: $0.0024
- **Verdict: NO LEAKS - none of the 80 questions could be answered without the picture**

A *leak* is a question answered exactly right with no picture. *Partial* is the average partial score without the picture (list questions give partial credit), i.e. how much can be guessed at all.

| Question type | Asked | Leaks | Average partial score without picture |
|---|---|---|---|
| defect_list | 20 | 0 | 0.00 |
| empty_footprints | 20 | 0 | 0.00 |
| polarity_marks | 20 | 0 | 0.00 |
| resistor_marking | 20 | 0 | 0.00 |
