"""Station 9 - the evaluation report.

Reads the saved model replies (<out>/responses.jsonl) and the answer keys (<out>/tasks.jsonl), scores every reply
with the same deterministic scorer used everywhere else, and writes

  <out>/report.md     the report in Markdown (tables)
  <out>/report.html   the same report as one self-contained web page with bar charts
  <out>/results.csv   one row per (model, question): the scored answer, for anyone who wants to re-analyse

No model is called: everything comes from saved replies, so the report can be rebuilt for free at any time.
Domain plug-ins can add their own sections through a `report_sections(ctx)` function (the PCB plug-in adds
polarity-by-part-type and faults-found-by-type).
"""
from __future__ import annotations

import csv
import html
import importlib
import json
import math
from collections import defaultdict
from pathlib import Path

from .records import read_tasks
from .scoring import score

TYPE_NAMES = {"defect_list": "Find every fault", "polarity_marks": "Polarity marks",
              "resistor_marking": "Read a code", "empty_footprints": "Empty footprints"}
TWIN_NAMES = {"A": "A: one fault fixed / added", "B": "B: new board colour", "C": "C: glare over a code"}


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def avg(vals):
    """Mean with exact summation and half-up rounding to 2 decimals, so every machine and Python version prints
    the same number (Python 3.12 changed how sum() adds floats)."""
    vals = list(vals)
    if not vals:
        return "-"
    from decimal import Decimal, ROUND_HALF_UP
    return str(Decimal(repr(round(math.fsum(vals) / len(vals), 9))).quantize(Decimal("0.01"), ROUND_HALF_UP))


def pct(k, n):
    return f"{k}/{n} ({k / n:.0%})" if n else "-"


def ci(k, n):
    lo, hi = wilson(k, n)
    return f"{lo:.0%}-{hi:.0%}" if n else "-"


class Section:
    """A titled block of text plus tables. A table is (header, rows, bar_col): bar_col names a column whose
    value (a 0..1 fraction stored in the row's last hidden element) is drawn as a bar in the HTML version."""

    def __init__(self, title, text="", tables=None, level=2):
        self.title, self.text, self.tables, self.level = title, text, tables or [], level


def short(m):
    return m.split("/", 1)[-1]


def load(out: Path):
    tasks = {t.task_id: t for t in read_tasks(out)}
    latest = {}
    f = out / "responses.jsonl"
    if f.exists():
        for line in open(f, encoding="utf-8"):
            r = json.loads(line)
            if r.get("blind"):
                continue
            latest[(r["model"], r["task_id"])] = r
    rows = []
    for (model, tid), r in latest.items():
        if r["status"] != "ok" or tid not in tasks:
            continue
        t = tasks[tid]
        s = score(t.schema, r["reply"], t.answer)
        tw = t.meta.get("twin", {})
        rows.append({"model": model, "task_id": tid, "type": t.question_type, "level": t.level,
                     "board": t.meta.get("board"), "twin": tw.get("kind", ""), "pair_with": tw.get("pair_with") or "",
                     "format_ok": s["format_ok"], "correct": bool(s["correct"]), "score": s["score"],
                     "missed": s.get("missed", []), "false_alarms": s.get("false_alarms", []),
                     "tp": s.get("tp", 0), "parsed": s.get("parsed"), "verdict_ok": s.get("verdict_ok"),
                     "schema": t.schema, "answer": t.answer,
                     "finish_reason": r.get("finish_reason"), "mode": r.get("mode", "normal"), "reply": r["reply"]})
    costs = defaultdict(lambda: {"n": 0, "usd": 0.0, "in": 0, "think": 0, "out": 0})
    for cf in (out / "cache").glob("*.json") if (out / "cache").exists() else []:
        try:
            rec = json.loads(cf.read_text(encoding="utf-8"))
        except Exception:
            continue
        m = rec.get("model")
        if not m or rec.get("status") != "ok":
            continue
        u = rec.get("usage", {})
        c = costs[m]; c["n"] += 1; c["usd"] += rec.get("cost_usd") or 0.0
        c["in"] += u.get("promptTokenCount", u.get("prompt_tokens", 0)) or 0
        c["think"] += u.get("thoughtsTokenCount", 0) or 0
        c["out"] += u.get("candidatesTokenCount", u.get("completion_tokens", 0)) or 0
    return tasks, rows, costs


def build(out: Path):
    out = Path(out)
    tasks, rows, costs = load(out)
    if not rows:
        return None, None
    models = sorted({r["model"] for r in rows},                       # weakest first, strongest last
                    key=lambda m: sum(r["correct"] for r in rows if r["model"] == m and not r["twin"]))
    orig = [r for r in rows if not r["twin"]]
    types = [t for t in TYPE_NAMES if any(r["type"] == t for r in rows)] + \
        sorted({r["type"] for r in rows} - set(TYPE_NAMES))
    levels = sorted({r["level"] for r in rows})
    n_boards = len({t.meta.get("board") for t in tasks.values()})
    n_orig = sum(1 for t in tasks.values() if "twin" not in t.meta)
    secs = []

    # ---------------------------------------------------------------- what was run
    run_rows = []
    for m in models:
        mr = [r for r in rows if r["model"] == m]
        c = costs.get(m, {})
        run_rows.append([short(m), str(len(mr)), str(sum(not r["format_ok"] for r in mr)),
                         ", ".join(sorted({r["mode"] for r in mr})),
                         f"${c.get('usd', 0):.2f}" if c else "-",
                         f"{c.get('think', 0):,}" if c else "-"])
    secs.append(Section("What was run", (
        f"**Dataset:** {n_boards} boards (levels {levels[0]}-{levels[-1]}), {len(tasks)} questions: "
        f"{n_orig} on the original boards and {len(tasks) - n_orig} on their twins. Every model saw exactly the same "
        f"questions and pictures, at temperature 0. All numbers below are computed by code from the saved replies; "
        f"no model graded another model."),
        [(["Model", "Answers", "Format failures", "Mode", "Cost", "Thinking tokens"], run_rows, None)]))

    # ---------------------------------------------------------------- headline
    head = []
    for m in models:
        mo = [r for r in orig if r["model"] == m]
        k, n = sum(r["correct"] for r in mo), len(mo)
        head.append([short(m), pct(k, n), ci(k, n), avg(r['score'] for r in mo), k / n if n else 0])
    secs.append(Section("Headline: original boards", (
        "*Fully right* means the whole answer matches the key (every fault, every mark, every empty footprint). "
        "*Partial score* gives credit per item (set F1) and is 1.00 for a perfect answer. 95% CI is the Wilson "
        "interval on *fully right*."),
        [(["Model", "Fully right", "95% CI", "Partial score"], head, "Fully right")]))

    # ---------------------------------------------------------------- by question type
    tt = []
    for q in types:
        row = [TYPE_NAMES.get(q, q)]
        for m in models:
            mo = [r for r in orig if r["model"] == m and r["type"] == q]
            k, n = sum(r["correct"] for r in mo), len(mo)
            row.append(f"{pct(k, n)} · {avg(r['score'] for r in mo)}" if n else "-")
        tt.append(row)
    secs.append(Section("By question type (original boards)", "Each cell: fully right (share) · partial score.",
                        [(["Question"] + [short(m) for m in models], tt, None)]))

    # ---------------------------------------------------------------- precision / recall / F1
    from . import metrics as M
    T = M.table(rows, models, types)
    mt = []
    for q in types:
        for m in models:
            d = T.get((m, q))
            if not d:
                continue
            if d["set"]:
                mt.append([TYPE_NAMES.get(q, q), short(m), f"{d['acc']:.0%}", f"{d['P']:.2f}", f"{d['R']:.2f}",
                           f"{d['F1']:.2f}", f"{d['tp']} / {d['fp']} / {d['fn']}"])
            else:
                mt.append([TYPE_NAMES.get(q, q), short(m), f"{d['acc']:.0%}", "-", "-", "-", "-"])
    secs.append(Section("Precision, recall and F1 (original boards)", (
        "For list answers every listed item counts: a *true positive* (TP) is an item that is in the answer key, a "
        "*false positive* (FP) is an item the model invented, a *false negative* (FN) is an item it left out. "
        "Precision = TP/(TP+FP): how much of what it said is right. Recall = TP/(TP+FN): how much of the truth it "
        "found. F1 combines both. Counts are summed over all questions (micro-average). Accuracy = questions answered "
        "exactly right. Reading a code has a single answer, so only accuracy applies."),
        [(["Question", "Model", "Accuracy", "Precision", "Recall", "F1", "TP / FP / FN"], mt, None)]))

    # ---------------------------------------------------------------- by level
    lt = []
    for lv in levels:
        row = [f"Level {lv}" + (" (warm-up)" if lv <= 2 else "")]
        for m in models:
            mo = [r for r in orig if r["model"] == m and r["level"] == lv]
            k, n = sum(r["correct"] for r in mo), len(mo)
            row.append(f"{pct(k, n)} · {avg(r['score'] for r in mo)}" if n else "-")
        lt.append(row)
    secs.append(Section("By difficulty level (original boards)", (
        "Levels 1-2 are kept as warm-ups: the practice model (station 5) found them too easy. Levels 3-5 are the "
        "main test."), [(["Level"] + [short(m) for m in models], lt, None)]))
    for m in models:
        grid = []
        for q in types:
            row = [TYPE_NAMES.get(q, q)]
            for lv in levels:
                mo = [r for r in orig if r["model"] == m and r["type"] == q and r["level"] == lv]
                k, n = sum(r["correct"] for r in mo), len(mo)
                row.append(f"{k}/{n} · {avg(r['score'] for r in mo)}" if n else "-")
            grid.append(row)
        secs.append(Section(f"{short(m)}: question type x level", "", [(["Question"] + [f"L{lv}" for lv in levels],
                                                                         grid, None)], level=3))

    # ---------------------------------------------------------------- twins
    if any(r["twin"] for r in rows):
        twt = []
        for kind in ("A", "B", "C"):
            row = [TWIN_NAMES[kind]]
            for m in models:
                by = {r["task_id"]: r for r in rows if r["model"] == m}
                pairs = [(by.get(r["pair_with"]), r) for r in by.values() if r["twin"] == kind and r["pair_with"]]
                pairs = [(o, t) for o, t in pairs if o]
                o_ok = [p for p in pairs if p[0]["correct"]]
                both = sum(1 for o, t in o_ok if t["correct"])
                row.append(f"{both} of {len(o_ok)} ({both / len(o_ok):.0%})" if o_ok else "-")
            twt.append(row)
        secs.append(Section("Twins: does the answer change only when it should?", (
            "A twin is a copy of a board with exactly one controlled change, so the correct answer is known in "
            "advance. **A** fixes one fault (or adds one to a clean board): the answer must change. **B** repaints the "
            "board: the answer must not change. **C** puts glare over a printed code: the only honest answer is "
            "CANNOT_DETERMINE. Each cell: of the questions a model got right on the original board, how many it also "
            "got right on the twin (a model that really looks should keep them all)."),
            [(["Twin"] + [short(m) for m in models], twt, None)]))

    # ---------------------------------------------------------------- plug-in sections
    fams = {t.family for t in tasks.values()}
    for fam in sorted(fams):
        try:
            mod = importlib.import_module(f"vtf.plugins.{fam}.analysis")
        except ImportError:
            continue
        secs += mod.report_sections({"out": out, "tasks": tasks, "rows": rows, "models": models,
                                     "Section": Section, "pct": pct, "short": short})

    # ---------------------------------------------------------------- examples of failures
    ex = []
    for m in models:
        wrong = [r for r in orig if r["model"] == m and not r["correct"] and r["format_ok"]]
        seen = set()
        for r in sorted(wrong, key=lambda r: (-r["level"], r["type"])):
            if r["type"] in seen:
                continue
            seen.add(r["type"])
            key = tasks[r["task_id"]].answer
            reply = " ".join(r["reply"].replace("```json", "").replace("```", "").split())
            ex.append([short(m), r["task_id"], json.dumps(key)[:140], reply[:160]])
    secs.append(Section("Examples of wrong answers", "One per model and question type (hardest level first).",
                        [(["Model", "Question", "Answer key", "Model reply"], ex, None)]))

    # ---------------------------------------------------------------- evidence
    ev = []
    for name, what in [("verify.json", "Every board rebuilt from its seed: identical pixels and answers"),
                       ("selftest.md", "Planted errors: does the pipeline catch them?"),
                       ("practice/", "Station 5: practice-model difficulty check per level"),
                       ("leakcheck/report.md", "Station 6: questions asked without the picture"),
                       ("evaluation/batch_state.json", "Batch job ids, submission times and costs"),
                       ("results.csv", "Every scored answer of every model")]:
        if (out / name).exists():
            ev.append([name, what])
    secs.append(Section("Where the evidence is", "", [(["File", "What it shows"], ev, None)]))

    # results.csv
    with open(out / "results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["model", "task_id", "question_type", "level", "board", "twin", "pair_with", "format_ok",
                    "correct", "partial_score", "missed", "false_alarms", "finish_reason", "mode", "reply"])
        for r in sorted(rows, key=lambda r: (r["model"], r["task_id"])):
            w.writerow([r["model"], r["task_id"], r["type"], r["level"], r["board"], r["twin"], r["pair_with"],
                        r["format_ok"], r["correct"], r["score"], json.dumps(r["missed"]),
                        json.dumps(r["false_alarms"]), r["finish_reason"], r["mode"], r["reply"][:4000]])
    return secs, {"models": models, "n_tasks": len(tasks), "n_boards": n_boards}


def to_markdown(secs, title):
    md = [f"# {title}", ""]
    for s in secs:
        md += ["#" * s.level + " " + s.title, ""]
        if s.text:
            md += [s.text, ""]
        for header, rows, _bar in s.tables:
            md.append("| " + " | ".join(header) + " |")
            md.append("|" + "---|" * len(header))
            for r in rows:
                md.append("| " + " | ".join(str(c).replace("|", "/") for c in r[:len(header)]) + " |")
            md.append("")
    return "\n".join(md) + "\n"


def _md_inline(text):
    t = html.escape(text)
    out, bold, ital = [], False, False
    i = 0
    while i < len(t):
        if t.startswith("**", i):
            out.append("</b>" if bold else "<b>"); bold = not bold; i += 2
        elif t[i] == "*":
            out.append("</i>" if ital else "<i>"); ital = not ital; i += 1
        else:
            out.append(t[i]); i += 1
    return "".join(out)


def to_html(secs, title):
    css = """
:root{color-scheme:light dark;--bg:light-dark(#f6f7f5,#0f1613);--card:light-dark(#fff,#16221c);--ink:light-dark(#13201a,#e6eee9);
--mute:light-dark(#56665e,#9fb1a8);--line:light-dark(#dbe3de,#25372e);--bar:#1f7a4f;--green:#0f4a33}
:root[data-theme=light]{color-scheme:light}:root[data-theme=dark]{color-scheme:dark}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,Segoe UI,sans-serif}
header{background:var(--green);color:#fff;padding:28px max(4vw,16px)}header h1{margin:0;font-size:clamp(26px,3.4vw,36px);line-height:1.1}
header p{margin:6px 0 0;color:#cfe3d8}main{max-width:1200px;margin:0 auto;padding:12px max(4vw,16px) 48px}
h2{font-size:24px;margin:34px 0 8px}h3{font-size:18px;margin:24px 0 6px;color:var(--mute)}p{max-width:80ch}
.tw{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px;margin:8px 0 14px}
table{border-collapse:collapse;width:100%;font-size:14.5px}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--mute);font-weight:600}tr:last-child td{border-bottom:0}td.c{word-break:break-word;font-family:ui-monospace,Consolas,monospace;font-size:12.5px}
.bar{height:10px;border-radius:5px;background:var(--bar);margin-top:4px}.bg{background:var(--line);border-radius:5px;width:160px;max-width:100%}
"""
    body = [f"<header><h1>{html.escape(title)}</h1><p>PCB Visual Task Factory · generated from saved replies by "
            f"<code>python -m vtf report</code></p></header><main>"]
    for s in secs:
        tag = "h2" if s.level <= 2 else "h3"
        body.append(f"<{tag}>{html.escape(s.title)}</{tag}>")
        if s.text:
            body.append(f"<p>{_md_inline(s.text)}</p>")
        for header, rows, bar in s.tables:
            bi = header.index(bar) if bar in header else -1
            body.append('<div class="tw"><table><tr>' + "".join(f"<th>{html.escape(h)}</th>" for h in header) + "</tr>")
            for r in rows:
                cells = []
                for j, c in enumerate(r[:len(header)]):
                    cls = ' class="c"' if header[j] in ("Answer key", "Model reply") else ""
                    inner = html.escape(str(c))
                    if j == bi:
                        frac = r[-1] if isinstance(r[-1], (int, float)) else 0
                        inner += f'<div class="bg"><div class="bar" style="width:{frac * 100:.0f}%"></div></div>'
                    cells.append(f"<td{cls}>{inner}</td>")
                body.append("<tr>" + "".join(cells) + "</tr>")
            body.append("</table></div>")
    body.append("</main>")
    return (f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' "
            f"content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title><style>{css}</style>"
            f"</head><body>{''.join(body)}</body></html>")


def write_report(out):
    out = Path(out)
    secs, info = build(out)
    if secs is None:
        print("no replies yet"); return None
    title = "PCB inspection evaluation: results"
    (out / "report.md").write_text(to_markdown(secs, title), encoding="utf-8")
    (out / "report.html").write_text(to_html(secs, title), encoding="utf-8")
    print(f"Report for {len(info['models'])} models, {info['n_tasks']} questions -> "
          f"{out / 'report.md'}, {out / 'report.html'}, {out / 'results.csv'}")
    return secs
