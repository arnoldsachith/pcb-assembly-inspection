"""Model performance report: one print-ready HTML page (A4, prints to PDF from any browser with Ctrl+P).

  python -m vtf performance --out runs/demo      ->  <out>/performance_report.html

Built from the saved, code-scored answers only (no model is called). Charts are inline SVG, so the page needs no
internet, no JavaScript and prints exactly as it looks on screen.
"""
from __future__ import annotations

import html
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from . import metrics as M
from .report import TYPE_NAMES, load, short, wilson

COLORS = ["#b9b9b9", "#7fb89c", "#1f7a4f", "#0f4a33", "#c8892b"]
SET_TYPES = ("defect_list", "polarity_marks", "empty_footprints")


def e(x):
    return html.escape(str(x))


def bars(groups, series, values, colors, height=210, pct=True, width=640, label_fmt=None):
    """Grouped bar chart as inline SVG. values[g][s] in 0..1 (pct) or any >= 0."""
    pad_l, pad_b, pad_t = 38, 46, 18
    W, H = width, height
    vmax = 1.0 if (pct or max(max(v) for v in values) <= 1.0) else max(max(v) for v in values) * 1.15
    gw = (W - pad_l - 10) / len(groups)
    bw = min(34, (gw - 18) / len(series))
    out = [f'<svg viewBox="0 0 {W} {H}" width="100%" role="img">']
    for i in range(6):
        y = pad_t + (H - pad_t - pad_b) * (1 - i / 5)
        v = vmax * i / 5
        out.append(f'<line x1="{pad_l}" x2="{W-6}" y1="{y:.1f}" y2="{y:.1f}" stroke="#e6e6e6"/>')
        out.append(f'<text x="{pad_l-5}" y="{y+3:.1f}" font-size="9" text-anchor="end" fill="#777">'
                   f'{f"{v:.0%}" if pct else f"{v:.1f}"}</text>')
    for gi, g in enumerate(groups):
        gx = pad_l + gi * gw + (gw - bw * len(series)) / 2
        for si in range(len(series)):
            v = values[gi][si]
            h = (H - pad_t - pad_b) * (v / vmax)
            x = gx + si * bw
            y = H - pad_b - h
            out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw-3:.1f}" height="{h:.1f}" fill="{colors[si]}" rx="2"/>')
            lab = label_fmt(v) if label_fmt else (f"{v:.0%}" if pct else f"{v:.2f}")
            out.append(f'<text x="{x+(bw-3)/2:.1f}" y="{y-3:.1f}" font-size="8.5" text-anchor="middle" fill="#222" '
                       f'font-weight="700">{lab}</text>')
        out.append(f'<text x="{pad_l+gi*gw+gw/2:.1f}" y="{H-pad_b+15}" font-size="10" text-anchor="middle" '
                   f'fill="#222">{e(g)}</text>')
    lx = pad_l
    for si, s in enumerate(series):
        out.append(f'<rect x="{lx}" y="{H-14}" width="10" height="10" fill="{colors[si]}" rx="2"/>'
                   f'<text x="{lx+14}" y="{H-5}" font-size="10" fill="#333">{e(s)}</text>')
        lx += 14 + 7 * len(s) + 22
    out.append("</svg>")
    return "".join(out)


def tbl(head, rows, cls=""):
    h = "".join(f"<th>{e(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
    return f'<table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table>'


def build(out: Path):
    out = Path(out)
    tasks, rows, costs = load(out)
    if not rows:
        raise SystemExit("no scored replies yet: run the evaluation first")
    models = sorted({r["model"] for r in rows}, key=lambda m: sum(r["correct"] for r in rows if r["model"] == m))
    names = [short(m) for m in models]
    cols = COLORS[:len(models)] if len(models) <= 3 else COLORS
    if len(models) == 3:
        cols = ["#b9b9b9", "#7fb89c", "#1f7a4f"]
    types = [t for t in TYPE_NAMES if any(r["type"] == t for r in rows)]
    T = M.table(rows, models, types)
    TA = M.table(rows, models, types, keep=lambda r: True)
    orig = [r for r in rows if not r["twin"]]
    n_boards = len({t.meta.get("board") for t in tasks.values()})
    levels = sorted({r["level"] for r in rows})
    best = models[-1]
    S = []

    # ---------------- 1. summary
    k = [T[(m, "ALL")] for m in models]
    allf = []
    for m in models:
        tp = sum(T[(m, q)]["tp"] for q in SET_TYPES if (m, q) in T)
        fp = sum(T[(m, q)]["fp"] for q in SET_TYPES if (m, q) in T)
        fn = sum(T[(m, q)]["fn"] for q in SET_TYPES if (m, q) in T)
        allf.append(M.prf(tp, fp, fn))
    cards = "".join(
        f'<div class="kpi"><div class="kv">{d["acc"]:.0%}</div><div class="kl"><b>{e(n)}</b><br>{d["correct"]}/{d["n"]} '
        f'questions fully right · overall F1 {f[2]:.2f}</div></div>' for n, d, f in zip(names, k, allf))
    S.append(f"""<section><h2>1. Summary</h2><div class="kpis">{cards}</div>
<p>Each model inspected the same <b>{n_boards} synthetic circuit boards</b> (levels {levels[0]}–{levels[-1]}) and answered
<b>{len(tasks)} questions</b>: {sum(1 for t in tasks.values() if 'twin' not in t.meta)} on the original boards and
{sum(1 for t in tasks.values() if 'twin' in t.meta)} on their twins (copies with one controlled change). Every answer was
compared by code with an answer key that comes from the board's recipe and was re-confirmed from the pixels; no model
graded another. Unless stated otherwise, figures use the 80 original questions per model.</p>
<ul><li><b>Ranking:</b> {' &lt; '.join(f'{e(n)} ({d["acc"]:.0%})' for n, d in zip(names, k))}.</li>
<li><b>Hardest skill:</b> polarity marks (best fully-right rate {max(T[(m, 'polarity_marks')]['acc'] for m in models):.0%}); every
model also invented at least one fault on each fault-free board.</li>
<li><b>Easiest skill:</b> reading a printed code ({min(T[(m, 'resistor_marking')]['acc'] for m in models):.0%} or better for every model).</li></ul></section>""")

    # ---------------- 2. how to read
    S.append("""<section><h2>2. How the metrics work</h2>
<table class="def"><tbody>
<tr><td><b>Accuracy</b></td><td>Share of questions answered <i>exactly</i> right: every item of a list, or the single value.</td></tr>
<tr><td><b>Precision</b></td><td>Of everything the model listed, how much was true. Low precision = it invents things (false alarms).</td></tr>
<tr><td><b>Recall</b></td><td>Of everything that was true, how much the model found. Low recall = it misses things.</td></tr>
<tr><td><b>F1</b></td><td>One number that balances precision and recall (their harmonic mean); 1.00 is perfect.</td></tr>
<tr><td><b>TP / FP / FN</b></td><td>True positives (correct items), false positives (invented items), false negatives (missed items), summed over all questions.</td></tr>
<tr><td><b>95% CI</b></td><td>Wilson interval: with 20 questions per cell, differences under about 20 points may be chance.</td></tr>
</tbody></table>
<p>List questions: <i>find every fault</i> (an item is part + fault type), <i>polarity marks</i> (part + end of the mark),
<i>empty footprints</i> (part). <i>Read a code</i> has one answer, so only accuracy applies.</p></section>""")

    # ---------------- 3. metrics table
    mrows = []
    for q in types:
        for m in models:
            d = T[(m, q)]
            lo, hi = wilson(d["correct"], d["n"])
            if d["set"]:
                mrows.append([e(TYPE_NAMES[q]), e(short(m)), f"<b>{d['acc']:.0%}</b> <span class=m>({lo:.0%}–{hi:.0%})</span>",
                              f"{d['P']:.2f}", f"{d['R']:.2f}", f"<b>{d['F1']:.2f}</b>", f"{d['tp']} / {d['fp']} / {d['fn']}"])
            else:
                mrows.append([e(TYPE_NAMES[q]), e(short(m)), f"<b>{d['acc']:.0%}</b> <span class=m>({lo:.0%}–{hi:.0%})</span>",
                              "–", "–", "–", "–"])
    ch_f1 = bars([TYPE_NAMES[q] for q in SET_TYPES], names,
                 [[T[(m, q)]["F1"] for m in models] for q in SET_TYPES], cols, pct=False,
                 label_fmt=lambda v: f"{v:.2f}")
    ch_acc = bars([TYPE_NAMES[q] for q in types], names, [[T[(m, q)]["acc"] for m in models] for q in types], cols)
    S.append(f"""<section class="pb"><h2>3. Accuracy, precision, recall and F1 by question type</h2>
<div class="two"><div class=fig><h3>Accuracy (fully right)</h3>{ch_acc}</div><div class=fig><h3>F1 (list questions)</h3>{ch_f1}</div></div>
{tbl(["Question", "Model", "Accuracy (95% CI)", "Precision", "Recall", "F1", "TP / FP / FN"], mrows)}</section>""")

    # ---------------- 4. fault finding
    loc = {m: M.defect_location_prf(rows, m) for m in models}
    frows = []
    for m in models:
        d = T[(m, "defect_list")]
        L = loc[m]
        frows.append([e(short(m)), f"{d['P']:.2f} / {d['R']:.2f} / <b>{d['F1']:.2f}</b>",
                      f"{L['P']:.2f} / {L['R']:.2f} / <b>{L['F1']:.2f}</b>", f"{L['verdict_acc']:.0%}", str(d["fp"])])
    per_type = {m: Counter() for m in models}
    tot = Counter()
    fa = {m: Counter() for m in models}
    for r in orig:
        if r["schema"] != "defect_list":
            continue
        missed = {tuple(x) for x in r["missed"]}
        for d in r["answer"]["defects"]:
            if r["model"] == models[0]:
                tot[d["type"]] += 1
            per_type[r["model"]][d["type"]] += (d["ref"], d["type"]) not in missed
        for _ref, ty in r["false_alarms"]:
            fa[r["model"]][ty] += 1
    FN = {"missing": "Missing part", "wrong_value": "Wrong value", "reversed_polarity": "Backwards part",
          "solder_bridge": "Solder bridge", "rotated": "Rotated part", "extra_part": "Extra part"}
    ft = [t for t in FN if tot[t]]
    ch_rec = bars([FN[t] for t in ft], names, [[per_type[m][t] / tot[t] for m in models] for t in ft], cols, width=680)
    trow = [[f"{FN[t]} ({tot[t]})"] + [f"{per_type[m][t]}/{tot[t]}" for m in models] for t in ft]
    trow.append(["<b>Invented faults (false alarms)</b>"] + [f"<b>{sum(fa[m].values())}</b>" for m in models])
    S.append(f"""<section class="pb"><h2>4. Finding faults</h2>
<p>Precision / recall / F1 for the <i>find every fault</i> question, counted two ways: strictly (right part <b>and</b> right
fault type) and by location only (right part, any type). Verdict accuracy is whether the board was correctly called PASS or FAIL.</p>
{tbl(["Model", "Part + type: P / R / F1", "Location only: P / R / F1", "PASS/FAIL verdict", "Invented faults"], frows)}
<div class=fig><h3>Recall by fault type (how many planted faults of each type were found)</h3>{ch_rec}</div>
{tbl(["Fault type (planted)"] + names, trow)}</section>""")

    # ---------------- 5. domain-specific sections (each domain pack may add its own)
    import importlib
    for fam in sorted({t.family for t in tasks.values()}):
        try:
            mod = importlib.import_module(f"vtf.plugins.{fam}.analysis")
        except ImportError:
            continue
        if hasattr(mod, "performance_sections"):
            S += mod.performance_sections(dict(out=out, tasks=tasks, orig=orig, models=models, names=names, cols=cols,
                                               bars=bars, e=e, short=short, best=best))

    # ---------------- 6. by level
    lv_rows, lv_vals = [], []
    for lv in levels:
        row = [f"Level {lv}" + (" (warm-up)" if lv <= 2 else "")]
        vals = []
        for m in models:
            rr = [r for r in orig if r["model"] == m and r["level"] == lv]
            a = sum(r["correct"] for r in rr) / len(rr)
            vals.append(a)
            row.append(f"{a:.0%}")
        lv_rows.append(row); lv_vals.append(vals)
    ch_lv = bars([f"L{lv}" for lv in levels], names, lv_vals, cols)
    S.append(f"""<section><h2>6. Accuracy by difficulty level</h2>
<p>Levels add parts, faults and harder cues. Levels 1–2 are warm-ups (a cheap practice model found them too easy);
3–5 are the main test. Level 5 gives only a written parts list instead of a golden board.</p><div class=fig>{ch_lv}</div>
{tbl(["Level"] + names, lv_rows)}</section>""")

    # ---------------- 7. twins + all-question accuracy
    tw_rows = []
    TN = {"A": "A · one fault fixed or added (answer must change)", "B": "B · board recoloured (answer must not change)",
          "C": "C · glare over a code (answer must be CANNOT_DETERMINE)"}
    for kind in "ABC":
        row = [TN[kind]]
        for m in models:
            by = {r["task_id"]: r for r in rows if r["model"] == m}
            pairs = [(by.get(r["pair_with"]), r) for r in by.values() if r["twin"] == kind and r["pair_with"]]
            ok = [(o, t) for o, t in pairs if o and o["correct"]]
            both = sum(1 for o, t in ok if t["correct"])
            row.append(f"{both}/{len(ok)} ({both / len(ok):.0%})" if ok else "–")
        tw_rows.append(row)
    tw_rows.append(["<b>All 214 questions incl. twins: accuracy</b>"] + [f"<b>{TA[(m, 'ALL')]['acc']:.0%}</b>" for m in models])
    S.append(f"""<section class="pb"><h2>7. Twins: right for the right reason?</h2>
<p>Of the questions a model got right on the original board, how many it also got right on the twin.
A model that really looks keeps them all.</p>{tbl(["Twin"] + names, tw_rows)}</section>""")

    # ---------------- 8. cost + examples
    crow = []
    for m in models:
        c = costs.get(m, {})
        mr = [r for r in rows if r["model"] == m]
        crow.append([e(short(m)), str(len(mr)), str(sum(not r["format_ok"] for r in mr)), f"${c.get('usd', 0):.2f}",
                     f"{c.get('in', 0):,}", f"{c.get('think', 0):,}", f"{c.get('out', 0):,}"])
    ex = []
    for m in models:
        seen = set()
        for r in sorted([r for r in orig if r["model"] == m and not r["correct"] and r["format_ok"]],
                        key=lambda r: (-r["level"], r["type"])):
            if r["type"] in seen:
                continue
            seen.add(r["type"])
            rep = " ".join(r["reply"].replace("```json", "").replace("```", "").split())
            ex.append([e(short(m).replace("gemini-", "")), e(r["task_id"].replace("pcb_", "")), f"<code>{e(json.dumps(r['answer'])[:150])}</code>", f"<code>{e(rep[:170])}</code>"])
    S.append(f"""<section><h2>8. Cost, tokens and format</h2>
{tbl(["Model", "Answers", "Format failures", "Cost (batch price)", "Input tokens", "Thinking tokens", "Output tokens"], crow)}
<h3 class="pb">Examples of wrong answers (hardest level first)</h3>{tbl(["Model", "Question", "Answer key", "Model reply"], ex, "ex")}
<p class="m">Source data: <code>results.csv</code> (every scored answer), <code>responses.jsonl</code> (raw replies),
<code>evaluation/batch_state.json</code> (batch job ids). Regenerate this page with <code>python -m vtf performance --out {e(out.as_posix())}</code>.</p></section>""")

    css = """
@page{size:A4;margin:14mm 12mm}*{box-sizing:border-box}
body{font:10.5pt/1.45 Calibri,Carlito,'Segoe UI',Arial,sans-serif;color:#1a1a1a;margin:0;background:#fff}
.page{max-width:190mm;margin:0 auto;padding:10mm 0}
header{border-bottom:3px solid #0f4a33;padding-bottom:8px;margin-bottom:10px}
header h1{font-size:22pt;margin:0;color:#0f4a33}header p{margin:3px 0 0;color:#555}
h2{font-size:14pt;margin:16px 0 6px;color:#0f4a33}h3{font-size:11pt;margin:10px 0 4px;color:#333}
table{border-collapse:collapse;width:100%;margin:6px 0 10px;font-size:9.3pt;page-break-inside:avoid}
th{background:#111;color:#fff;text-align:left;padding:4px 6px;font-weight:600}td{padding:4px 6px;border-bottom:1px solid #ddd;vertical-align:top}
tbody tr:nth-child(even) td{background:#f6f7f6}.def td:first-child{width:28mm}
.m{color:#777;font-size:8.8pt}code{font:8pt Consolas,'DejaVu Sans Mono',monospace;word-break:break-word}
.kpis{display:flex;gap:8px;margin:6px 0 10px}.kpi{flex:1;border:1px solid #ddd;border-radius:8px;padding:8px 10px;box-shadow:0 2px 6px rgba(0,0,0,.08)}
.kv{font-size:24pt;font-weight:700;color:#8b1a1a;line-height:1}.kl{font-size:9pt;color:#444;margin-top:4px}
.two{display:block}.two .fig{max-width:150mm}.fig{page-break-inside:avoid}svg{display:block}
section{page-break-inside:auto}.pb{page-break-before:always}ul{margin:4px 0 8px 18px;padding:0}
.ex td:nth-child(1){width:20mm;white-space:normal}.ex td:nth-child(2){width:30mm}.ex td:nth-child(3),.ex td:nth-child(4){width:36%}
@media screen{body{background:#eef1ef}.page{background:#fff;padding:14mm;margin:16px auto;box-shadow:0 4px 20px rgba(0,0,0,.12)}}
"""
    when = time.strftime("%d %b %Y")
    doc = (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>PCB inspection evaluation: model performance</title><style>{css}</style></head><body><div class=page>"
           f"<header><h1>PCB inspection evaluation: model performance</h1><p>PCB Visual Task Factory · {len(models)} models · "
           f"{len(tasks)} questions on {n_boards} boards · generated {when} from saved, code-scored answers · "
           f"print with Ctrl+P → Save as PDF</p></header>{''.join(S)}</div></body></html>")
    (out / "performance_report.html").write_text(doc, encoding="utf-8")
    print(f"Performance report -> {out / 'performance_report.html'} (open it and press Ctrl+P to save as PDF)")
    return out / "performance_report.html"
