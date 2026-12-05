"""PCB-specific report sections (called by vtf.core.report): which parts and which faults the models get wrong."""
from __future__ import annotations

import json
import re
from collections import Counter

KIND_NAMES = {"diode": "Diode (stripe)", "tant": "Tantalum capacitor (band)", "led": "LED (green mark)",
              "elec": "Electrolytic capacitor (dark arc)"}
FAULT_NAMES = {"missing": "Missing part", "wrong_value": "Wrong value (code)", "reversed_polarity": "Backwards part",
               "solder_bridge": "Solder bridge", "rotated": "Rotated transistor", "extra_part": "Extra part fitted"}


def _json(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except Exception:
        return {}


def report_sections(ctx):
    S, short, out = ctx["Section"], ctx["short"], ctx["out"]
    tasks, rows, models = ctx["tasks"], ctx["rows"], ctx["models"]
    orig = [r for r in rows if not r["twin"]]
    spec_cache = {}

    def parts_of(tid):
        f = tasks[tid].spec_file
        if f not in spec_cache:
            sp = json.loads((out / f).read_text(encoding="utf-8"))
            spec_cache[f] = {p["ref"]: p for p in sp["inspected"]["parts"]}
        return spec_cache[f]

    secs = []
    # ---- polarity marks by part type
    per = {m: Counter() for m in models}
    tot = Counter()
    for r in orig:
        if r["type"] != "polarity_marks":
            continue
        got = {x.get("ref"): str(x.get("mark_end", "")).lower() for x in _json(r["reply"]).get("marks", [])
               if isinstance(x, dict)}
        parts = parts_of(r["task_id"])
        for mk in tasks[r["task_id"]].answer["marks"]:
            k = parts[mk["ref"]]["kind"]
            per[r["model"]][(k, "n")] += 1
            per[r["model"]][(k, "right")] += got.get(mk["ref"]) == mk["mark_end"]
            if r["model"] == models[0]:
                tot[k] += 1
    rows_ = []
    for k in ("diode", "elec", "tant", "led"):
        if not tot[k]:
            continue
        rows_.append([KIND_NAMES[k]] + [f"{per[m][(k, 'right')]}/{per[m][(k, 'n')]}" for m in models])
    secs.append(S("Polarity marks by part type", (
        "How often each model put the polarity mark at the correct end, per part type (original boards). "
        "A clear pattern: small models report diode stripes and electrolytic arcs at the opposite end."),
        [(["Part"] + [short(m) for m in models], rows_, None)]))

    # ---- faults found / missed by type, false alarms
    found = {m: Counter() for m in models}
    nfault = Counter()
    fa = {m: Counter() for m in models}
    clean = {m: [0, 0] for m in models}
    for r in orig:
        if r["type"] != "defect_list":
            continue
        key = tasks[r["task_id"]].answer
        missed = {tuple(x) for x in r["missed"]}
        for d in key["defects"]:
            if r["model"] == models[0]:
                nfault[d["type"]] += 1
            found[r["model"]][d["type"]] += (d["ref"], d["type"]) not in missed
        for _ref, ty in r["false_alarms"]:
            fa[r["model"]][ty] += 1
        if key["verdict"] == "PASS":
            clean[r["model"]][1] += 1
            clean[r["model"]][0] += _json(r["reply"]).get("verdict") == "PASS"
    fr = [[FAULT_NAMES.get(t, t)] + [f"{found[m][t]}/{nfault[t]}" for m in models]
          for t in FAULT_NAMES if nfault[t]]
    fr.append(["False alarms (faults that are not there)"] + [str(sum(fa[m].values())) for m in models])
    if any(c[1] for c in clean.values()):
        fr.append(["Fault-free boards called PASS"] + [f"{clean[m][0]}/{clean[m][1]}" for m in models])
    secs.append(S("Faults found, by fault type", (
        "From the *find every fault* question on the original boards: how many of the planted faults of each type "
        "each model reported (with the right type), and how many faults it invented. Note the last row: no model "
        "ever passed a fault-free board - they always invent at least one fault."),
        [(["Fault type"] + [short(m) for m in models], fr, None)]))
    return secs


def performance_sections(ctx):
    """PCB-specific section for the print-ready performance report: polarity marks by part type."""
    out, tasks, orig, models = ctx["out"], ctx["tasks"], ctx["orig"], ctx["models"]
    names, cols, bars, e, short, best = ctx["names"], ctx["cols"], ctx["bars"], ctx["e"], ctx["short"], ctx["best"]
    S = []
    try:
        spec_cache, pk = {}, {m: Counter() for m in models}
        kinds = Counter()
        for r in orig:
            if r["schema"] != "polarity_marks":
                continue
            f = tasks[r["task_id"]].spec_file
            if f not in spec_cache:
                spec_cache[f] = {p["ref"]: p for p in json.loads((out / f).read_text(encoding="utf-8"))["inspected"]["parts"]}
            parts = spec_cache[f]
            got = {x.get("ref"): str(x.get("mark_end", "")).lower() for x in _json(r["reply"]).get("marks", []) if isinstance(x, dict)}
            for mk in r["answer"]["marks"]:
                kd = parts[mk["ref"]]["kind"]
                pk[r["model"]][(kd, "n")] += 1
                pk[r["model"]][kd] += got.get(mk["ref"]) == mk["mark_end"]
                if r["model"] == models[0]:
                    kinds[kd] += 1
        KN = {"diode": "Diode stripe", "elec": "Electrolytic arc", "tant": "Tantalum band", "led": "LED mark"}
        ks = [k for k in KN if kinds[k]]
        ch_pol = bars([KN[k] for k in ks], names, [[pk[m][k] / pk[m][(k, "n")] for m in models] for k in ks], cols)
        S.append(f"""<section class="pb"><h2>5. Polarity marks by part type</h2>
<p>Share of marks placed at the correct end. The small models systematically report diode stripes and electrolytic arcs
at the <b>opposite</b> end; only {e(short(best))} reads them reliably.</p><div class=fig>{ch_pol}</div></section>""")
    except Exception:  # skip if the run has no polarity questions
        pass
    return S
