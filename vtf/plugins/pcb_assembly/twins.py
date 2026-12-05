"""Twins: copies of a finished board with exactly ONE controlled change, so the correct answer is known in advance.

  Twin A  one fault changed  - board has faults: FIX one (it must drop off the list)
                               board is clean:   ADD one (PASS must become FAIL)
  Twin B  new board colour   - same faults, same answers (colour must not matter)
  Twin C  glare              - a shine covers the code on one resistor -> the reading must be CANNOT_DETERMINE

Every twin goes through the same independent pixel checker as the original board. A twin that fails its check
is not used (and the reason is recorded); nothing is ever kept without a check.
Each twin task carries meta["twin"] = {"kind", "change", "pair_with"} so the report can score pairs:
a model gets pair credit only when it answers the original AND the twin correctly.
"""
from __future__ import annotations

import copy
import json

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from ...core.records import pixel_hash, rng_for, spec_hash
from .board import plant_defects
from .checker import _body_box, derive_defects
from .render import STYLES, render

GLARE_WHITE = (250, 250, 248)


def _key(defects):
    return sorted((d["ref"], d["type"]) for d in defects)


def _fix_one(board, ins, d):
    """Undo one planted defect on a copy of the inspected board."""
    tw = copy.deepcopy(ins)
    by = {p["ref"]: p for p in tw["parts"]}
    ref_by = {p["ref"]: p for p in board["parts"]}
    p = by[d["ref"]]
    if d["type"] == "solder_bridge":
        tw["bridges"] = [b for b in tw["bridges"] if b["ref"] != d["ref"]]
    elif d["type"] == "wrong_value":
        p["code"] = ref_by[d["ref"]]["code"]
    else:                                   # missing / reversed_polarity / rotated / extra_part
        p["state"] = "ok"
    return tw


def _glare(img, part, px_mm):
    """White shine centred on the part body, large enough to cover its printed code."""
    x0, y0, x1, y1 = _body_box(part, px_mm, 1.0)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = (x1 - x0) * 0.75 + 6, (y1 - y0) * 0.85 + 6
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=GLARE_WHITE + (255,))
    out = Image.alpha_composite(img.convert("RGBA"), ov.filter(ImageFilter.GaussianBlur(3))).convert("RGB")
    return out


def _code_hidden(img, part, px_mm):
    """Check for twin C: the whole code area must be near-white, so no character can be read."""
    a = np.asarray(img).astype(int)
    x0, y0, x1, y1 = _body_box(part, px_mm, 0.8)
    crop = a[y0:y1, x0:x1]
    return crop.size > 0 and bool((crop.min(axis=2) > 225).mean() > 0.99)


def make_twins(bid, seed, level, cfg, board, ins, defects, style, base_tasks, out_dir):
    from . import plugin as P                 # question builders + constants (imported here to avoid a cycle)
    px = P.PX_MM
    rng = rng_for(P.NAME, "twins", seed, level)
    by_task = {t.task_id: t for t in base_tasks}
    img_ref = render(board, px, style)
    tasks, log = [], {"board": bid, "twins": {}}

    def save(img, name):
        rel = f"images/{bid}_{name}.png"
        img.save(out_dir / rel)
        return rel

    def write_spec(tag, spec):
        rel = f"specs/{bid}_{tag}.json"
        (out_dir / rel).write_text(json.dumps(spec, indent=1, default=str))
        return rel

    def pair(task_id):
        return task_id if task_id in by_task else None

    # ------------------------------------------------------------------ Twin A: fix one / add one
    twA = None
    if defects:
        for d in rng.sample(defects, len(defects)):                    # try each defect in seeded order
            tw = _fix_one(board, ins, d)
            new = [x for x in defects if x is not d]
            got, _ = derive_defects(board, img_ref, render(tw, px, style), px, style)
            if _key(got) == _key(new):
                twA = (tw, new, d, "fix"); break
    else:
        for k in range(6):                                               # add one fault of this level's types
            tw, new = plant_defects(rng_for(P.NAME, "twinA-add", seed, level, k), ins, dict(cfg, n_defects=(1, 1)))
            if not new:
                continue
            got, _ = derive_defects(board, img_ref, render(tw, px, style), px, style)
            if _key(got) == _key(new):
                twA = (tw, new, new[0], "add"); break
    if twA:
        tw, new, d, how = twA
        names = {"ref": f"images/{bid}_ref.png", "ins": save(render(tw, px, style), "twA_ins")}
        change = f"{how} {d['ref']} {d['type']}"
        spec = {"twin_of": bid, "kind": "A", "change": change, "inspected": tw, "defects": new}
        sf = write_spec("twA", spec)
        hashes = {"spec": spec_hash(spec), "ref_pixels": pixel_hash(out_dir / names["ref"]),
                  "ins_pixels": pixel_hash(out_dir / names["ins"])}
        meta = dict(by_task[f"{bid}_defect_list"].meta, n_defects=len(new),
                    defect_types=sorted({x["type"] for x in new}))
        m = lambda pw: dict(meta, twin={"kind": "A", "change": change, "pair_with": pw})
        tasks.append(P._task_defect_list(bid, "_twA", seed, level, cfg, board, new, names, sf,
                                         m(f"{bid}_defect_list"), hashes))
        part = {p["ref"]: p for p in tw["parts"]}[d["ref"]]
        # the board-wide question whose answer this one change alters
        if d["type"] == "reversed_polarity":
            tasks.append(P._task_polarity_marks(bid, "_twA", seed, level, tw, names, sf,
                                                m(pair(f"{bid}_polarity_marks")), hashes))
        elif d["type"] in ("missing", "extra_part"):
            tasks.append(P._task_empty_footprints(bid, "_twA", seed, level, tw, names, sf,
                                                  m(pair(f"{bid}_empty_footprints")), hashes))
        elif d["type"] == "wrong_value":
            tasks.append(P._task_marking(bid, "_twA", seed, level, part, new, names, sf,
                                         m(pair(f"{bid}_resistor_marking_{d['ref']}")), hashes))
        log["twins"]["A"] = change
    else:
        log["twins"]["A"] = "skipped: no change passed the pixel check"

    # ------------------------------------------------------------------ Twin B: another board colour
    others = [s for s in STYLES if s != style]
    for st in rng.sample(others, len(others)):                           # seeded order; first one that checks out
        rB, iB = render(board, px, st), render(ins, px, st)
        got, _ = derive_defects(board, rB, iB, px, st)
        if _key(got) == _key(defects):
            names = {"ref": save(rB, "twB_ref"), "ins": save(iB, "twB_ins")}
            spec = {"twin_of": bid, "kind": "B", "change": f"style {style} -> {st}", "style": st}
            sf = write_spec("twB", spec)
            hashes = {"spec": spec_hash(spec), "ref_pixels": pixel_hash(out_dir / names["ref"]),
                      "ins_pixels": pixel_hash(out_dir / names["ins"])}
            for t in base_tasks:
                meta = dict(t.meta, twin={"kind": "B", "change": spec["change"], "pair_with": t.task_id})
                images = [names["ref"], names["ins"]] if len(t.images) == 2 else [names["ins"]]
                tasks.append(P.Task(t.task_id.replace(bid, bid + "_twB", 1), t.family, t.family_version, seed,
                                    level, t.question_type, t.schema, t.question, images, t.answer, sf, meta,
                                    hashes))
            log["twins"]["B"] = spec["change"]
            break
    else:
        log["twins"]["B"] = "skipped: no other colour passed the pixel check"

    # ------------------------------------------------------------------ Twin C: glare over one resistor code
    base_q3 = [t for t in base_tasks if t.question_type == "resistor_marking"]
    if base_q3:
        ref = base_q3[0].answer["ref"]
        part = {p["ref"]: p for p in ins["parts"]}[ref]
        iC = _glare(render(ins, px, style), part, px)
        if _code_hidden(iC, part, px):
            names = {"ref": f"images/{bid}_ref.png", "ins": save(iC, "twC_ins")}
            spec = {"twin_of": bid, "kind": "C", "change": f"glare over {ref}", "glare_on": ref}
            sf = write_spec("twC", spec)
            hashes = {"spec": spec_hash(spec), "ref_pixels": pixel_hash(out_dir / names["ref"]),
                      "ins_pixels": pixel_hash(out_dir / names["ins"])}
            meta = dict(base_q3[0].meta, twin={"kind": "C", "change": spec["change"],
                                               "pair_with": base_q3[0].task_id})
            tasks.append(P._task_marking(bid, "_twC", seed, level, part, defects, names, sf, meta, hashes,
                                         answer="CANNOT_DETERMINE"))
            log["twins"]["C"] = spec["change"]
        else:
            log["twins"]["C"] = f"skipped: glare did not fully hide the code on {ref}"
    else:
        log["twins"]["C"] = "skipped: no marked resistor asked on this board"

    (out_dir / f"specs/{bid}_twins_log.json").write_text(json.dumps(log, indent=1))
    return tasks
