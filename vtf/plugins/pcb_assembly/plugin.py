"""PCB assembly domain pack: the five functions the nine stations call (configuration is in domain.json).

  make   station 1  seed + level -> blueprint of the golden board, the inspected board and its planted faults
  draw   station 2  blueprint -> picture
  ask    station 3  four question types, answer keys copied from the blueprint
  check  station 4  re-find every fault from the pixels alone (never sees the fault list)
  twin   station 7  A fix/add a fault, B recolour, C glare over a printed code

Question types (each with a fixed JSON answer form, defined in domain.json):
  defect_list   compare inspected board with reference (image, or text parts list at level 5); list every defect + verdict
  polarity_marks   for every polarized part: which end (left/right/top/bottom of the image) carries its mark?
  resistor_marking what characters are printed on resistor X? (read only, no decoding)
  empty_footprints list every footprint that has no part on it
"""
from __future__ import annotations

import copy

from ...core.domain import read_config
from ...core.records import Task, build_prompt, rng_for
from .board import make_board, parts_list_text
from .checker import decode_marking, derive_defects
from .render import render

CONFIG = read_config("pcb_assembly")
NAME = CONFIG["name"]
VERSION = CONFIG["version"]
PX_MM = CONFIG["px_mm"]
INTRO = CONFIG["intro"]
QUESTION_TYPES = list(CONFIG["questions"])


# ================================================================ the five functions
def make(seed: int, level: int):
    """Station 1 - blueprint: (dials, reference board, inspected board, planted faults)."""
    return make_board(seed, level)


def draw(scene: dict, style: str):
    """Station 2 - draw one board."""
    return render(scene, PX_MM, style)


def check(reference: dict, img_ref, img_ins, style: str):
    """Station 4 - re-derive the faults from pixels only."""
    return derive_defects(reference, img_ref, img_ins, PX_MM, style)


def ask(c: dict):
    """Station 3 - the questions for one board, answer keys copied from the blueprint."""
    bid, seed, level, cfg = c["bid"], c["seed"], c["level"], c["dials"]
    board, ins, defects, names = c["reference"], c["inspected"], c["faults"], c["names"]
    spec_file, meta, hashes = c["spec_file"], c["meta"], c["hashes"]
    rng = rng_for(NAME, "questions", seed, level)
    tasks = []

    # 1. defect list + verdict
    tasks.append(_task_defect_list(bid, "", seed, level, cfg, board, defects, names, spec_file, meta, hashes))

    # 2. where is the polarity mark on every fitted polarized part (open list: no 50/50 guess, no "looks fine" default)
    if polar_marks(ins):
        tasks.append(_task_polarity_marks(bid, "", seed, level, ins, names, spec_file, meta, hashes))

    # 3. the code printed on one marked resistor: a pure reading task (the model never has to decode it)
    marked = [p for p in ins["parts"] if p["kind"] == "res" and p.get("code")
              and p["state"] != "missing" and (not p.get("dnp") or p["state"] == "extra")]
    if marked:
        p = rng.choice(marked)
        tasks.append(_task_marking(bid, "", seed, level, p, defects, names, spec_file, meta, hashes))

    # 4. every footprint with no part on it (open list; every board has at least one, so [] is never right)
    tasks.append(_task_empty_footprints(bid, "", seed, level, ins, names, spec_file, meta, hashes))
    return tasks


def twin(c: dict, base_tasks):
    """Station 7 - twins A / B / C, each pixel-checked again."""
    from .twins import make_twins
    return make_twins(c["bid"], c["seed"], c["level"], c["dials"], c["reference"], c["inspected"], c["faults"],
                      c["style"], base_tasks, c["out_dir"])


def plant_unlogged(ins: dict):
    """Self-test: turn one correctly fitted polarized part round WITHOUT logging it (None if the board has none)."""
    ins2 = copy.deepcopy(ins)
    ok_polar = [p for p in ins2["parts"] if p["kind"] in ("diode", "tant", "led") and p["state"] == "ok"]
    if not ok_polar:
        return None
    ok_polar[0]["state"] = "reversed"
    return ins2


# ================================================================ helpers
def _q_defect_list(cfg, board, img_names):
    if cfg["reference"] == "image":
        q = (f"Image 1 is the approved reference board (golden sample). Image 2 is a board from the same production "
             f"line that is being inspected. Compare image 2 with image 1 and find every assembly defect on image 2.")
        images = [img_names["ref"], img_names["ins"]]
    else:
        q = (f"{INTRO} No reference image is available. The approved parts list and placement notes are:\n\n"
             f"{parts_list_text(board)}\n\nInspect the board against this list and find every assembly defect.")
        images = [img_names["ins"]]
    return q, images


# ---------------------------------------------------------------- one builder per question type
# `tag` is "" for the original board and "_twA" / "_twB" / "_twC" for its twins (it goes into the task id).
def _task_defect_list(bid, tag, seed, level, cfg, board, defects, names, spec_file, meta, hashes):
    q, images = _q_defect_list(cfg, board, names)
    ans = {"defects": [{"ref": d["ref"], "type": d["type"]} for d in defects],
           "verdict": "FAIL" if defects else "PASS"}
    return Task(f"{bid}{tag}_defect_list", NAME, VERSION, seed, level, "defect_list", "defect_list",
                build_prompt(q, "defect_list"), images, ans, spec_file, meta, hashes)


POLAR_KINDS = {"diode": 1, "tant": 1, "led": -1, "elec": -1}   # side (local x) of the mark when mounted correctly
_END = {0: ("right", "left"), 90: ("bottom", "top"), 180: ("left", "right"), 270: ("top", "bottom")}


def fitted(p):
    return p["state"] != "missing" and (not p.get("dnp") or p["state"] == "extra")


def mark_end(p):
    """Image direction of the polarity mark, from the part's rotation and whether it is reversed (y points down)."""
    side = POLAR_KINDS[p["kind"]] * (-1 if p["state"] == "reversed" else 1)
    pos, neg = _END[p.get("rot", 0) % 360]
    return pos if side > 0 else neg


def polar_marks(board):
    return sorted(({"ref": p["ref"], "mark_end": mark_end(p)} for p in board["parts"]
                   if p["kind"] in POLAR_KINDS and fitted(p)), key=lambda d: d["ref"])


def empty_footprints(board):
    return sorted(p["ref"] for p in board["parts"] if p["kind"] != "header" and not fitted(p))


def _task_polarity_marks(bid, tag, seed, level, ins, names, spec_file, meta, hashes):
    q = (f"{INTRO} Find every part on the board that carries a polarity mark, and for each one say at which "
         f"end of the part the mark is.")
    ans = {"marks": polar_marks(ins)}
    return Task(f"{bid}{tag}_polarity_marks", NAME, VERSION, seed, level, "polarity_marks", "polarity_marks",
                build_prompt(q, "polarity_marks"), [names["ins"]], ans, spec_file,
                dict(meta, n_marks=len(ans["marks"])), hashes)


def _task_marking(bid, tag, seed, level, p, defects, names, spec_file, meta, hashes, answer=None):
    """What is printed on resistor p. `answer` overrides the key (CANNOT_DETERMINE for a glare twin)."""
    code = next((d["marked_code"] for d in defects if d["ref"] == p["ref"] and d["type"] == "wrong_value"),
                p["code"])
    val = next((d["marked_ohms"] for d in defects if d["ref"] == p["ref"] and d["type"] == "wrong_value"),
               p["value_ohms"])
    if abs(decode_marking(code) - val) > 1e-6 * val:                     # internal consistency of the recipe
        raise AssertionError(f"{bid}: marking {code} decodes to {decode_marking(code)}, recipe says {val}")
    q = (f"{INTRO} Read the marking printed on the body of resistor {p['ref']}. "
         f"What characters are printed on it?")
    ans = {"ref": p["ref"], "marking": answer or code}
    return Task(f"{bid}{tag}_resistor_marking_{p['ref']}", NAME, VERSION, seed, level, "resistor_marking",
                "resistor_marking", build_prompt(q, "resistor_marking"), [names["ins"]], ans, spec_file,
                dict(meta, code=code, value_ohms=val, size=p["size"]), hashes)


def _task_empty_footprints(bid, tag, seed, level, ins, names, spec_file, meta, hashes):
    q = f"{INTRO} List every footprint on the board that has no part mounted on it."
    ans = {"empty": empty_footprints(ins)}
    return Task(f"{bid}{tag}_empty_footprints", NAME, VERSION, seed, level, "empty_footprints", "empty_footprints",
                build_prompt(q, "empty_footprints"), [names["ins"]], ans, spec_file,
                dict(meta, n_empty=len(ans["empty"])), hashes)
