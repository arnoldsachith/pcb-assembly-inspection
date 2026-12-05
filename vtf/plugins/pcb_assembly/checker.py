"""Independent pixel checker: re-derives the defect list from the two rendered images alone.

It knows the board GEOMETRY (where each footprint is, like an AOI machine's CAD import) but never
reads the defect list or the inspected spec. If its answer differs from the generator's answer key,
the board is rejected and logged.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

from .geometry import body_size, ic_side_pairs, pads_of, rot_point
from .render import MARGIN, SOLDER, STYLES

CHECK_KINDS = {"res", "cap", "led", "diode", "tant", "elec", "sot23", "soic8", "qfp48"}
POLAR_FLIP = {"diode", "tant", "led", "elec"}


def _px(v, px_mm):
    return int(round((v + MARGIN) * px_mm))


def _body_box(p, px_mm, scale=1.0):
    bw, bh = body_size(p)
    if p.get("rot", 0) % 180 == 90:
        bw, bh = bh, bw
    bw, bh = bw * scale, bh * scale
    return (_px(p["x"] - bw / 2, px_mm), _px(p["y"] - bh / 2, px_mm),
            _px(p["x"] + bw / 2, px_mm), _px(p["y"] + bh / 2, px_mm))


def _crop(a, box):
    x0, y0, x1, y1 = box
    return a[max(0, y0):y1, max(0, x0):x1].astype(float)


def _occupied(a, p, px_mm, empty_colours):
    """A footprint is occupied when most of its body area is NOT bare mask / pad / solder colour."""
    if p["kind"] == "elec":                    # aluminium top is solder-coloured: test against bare mask/pad only
        empty_colours = empty_colours[:3]
    core = _crop(a, _body_box(p, px_mm, 0.95 if p["kind"] == "elec" else 0.45)).reshape(-1, 3)
    if core.size == 0:
        return False
    d = np.min(np.stack([np.linalg.norm(core - np.array(c), axis=1) for c in empty_colours]), axis=0)
    return float((d > 35).mean()) > 0.5


def derive_defects(board_ref: dict, img_ref: Image.Image, img_ins: Image.Image, px_mm: int, style: str):
    st = STYLES[style]
    empty = [st["mask"], st["mask_cu"], st["pad"], st["pad_hi"], SOLDER]
    A, B = np.asarray(img_ref.convert("RGB")), np.asarray(img_ins.convert("RGB"))
    found, notes = [], []
    for p in board_ref["parts"]:
        if p["kind"] not in CHECK_KINDS:
            continue
        r_occ, i_occ = _occupied(A, p, px_mm, empty), _occupied(B, p, px_mm, empty)
        if r_occ and not i_occ:
            found.append({"ref": p["ref"], "type": "missing"}); continue
        if not r_occ and i_occ:
            found.append({"ref": p["ref"], "type": "extra_part"}); continue
        if not r_occ:
            continue
        box = _body_box(p, px_mm, 1.08)
        ca, cb = _crop(A, box), _crop(B, box)
        changed = float((np.abs(ca - cb).max(axis=2) > 50).mean())   # share of clearly changed pixels
        if changed < 0.01:
            continue
        diff = np.abs(ca - cb).mean()
        flipped = np.abs(ca[::-1, ::-1] - cb).mean()      # does the inspected body look like the reference turned 180 deg?
        if p["kind"] in POLAR_FLIP and flipped < diff:
            found.append({"ref": p["ref"], "type": "reversed_polarity"})
        elif p["kind"] == "sot23":
            found.append({"ref": p["ref"], "type": "rotated"})
        elif p["kind"] == "res":
            found.append({"ref": p["ref"], "type": "wrong_value"})
        elif p["kind"] in ("soic8", "qfp48"):
            pass                                            # body differences on ICs are handled as bridges below
        else:
            notes.append(f"{p['ref']}: unexplained body difference {diff:.1f}")
    # solder bridges: bright solder in the gap between two adjacent pads that is dark on the reference
    for p in board_ref["parts"]:
        if p["kind"] not in ("soic8", "qfp48"):
            continue
        pads = pads_of(p)
        for a, b in ic_side_pairs(p):
            (x1, y1), (x2, y2) = rot_point(p, *pads[a - 1][:2]), rot_point(p, *pads[b - 1][:2])
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            h = 0.06
            box = (_px(mx - h, px_mm), _px(my - h, px_mm), _px(mx + h, px_mm) + 1, _px(my + h, px_mm) + 1)
            ga, gb = _crop(A, box).mean(), _crop(B, box).mean()
            if gb - ga > 50:
                found.append({"ref": p["ref"], "type": "solder_bridge", "pins": [a, b]})
    # one entry per part (a bridge may be seen on two neighbouring gaps)
    seen, out = set(), []
    for d in found:
        key = (d["ref"], d["type"])
        if key not in seen:
            seen.add(key); out.append(d)
    return sorted(out, key=lambda d: d["ref"]), notes


# ---- independent decoder for resistor markings (written separately from the generator's encoder)
_E96_TEXT = ("100 102 105 107 110 113 115 118 121 124 127 130 133 137 140 143 147 150 154 158 162 165 169 174 "
             "178 182 187 191 196 200 205 210 215 221 226 232 237 243 249 255 261 267 274 280 287 294 301 309 "
             "316 324 332 340 348 357 365 374 383 392 402 412 422 432 442 453 464 475 487 499 511 523 536 549 "
             "562 576 590 604 619 634 649 665 681 698 715 732 750 768 787 806 825 845 866 887 909 931 953 976")
_E96_DECODE = {i + 1: int(v) for i, v in enumerate(_E96_TEXT.split())}
_LETTER = {"Z": 0.001, "Y": 0.01, "R": 0.01, "X": 0.1, "S": 0.1, "A": 1, "B": 10, "H": 10, "C": 100,
           "D": 1000, "E": 10000, "F": 100000}


def decode_marking(code: str) -> float:
    """'103' -> 10 * 10^3 = 10000 ; '01C' (EIA-96) -> 100 * 100 = 10000."""
    code = code.strip().upper()
    if len(code) == 3 and code[:2].isdigit() and code[2].isalpha():
        return _E96_DECODE[int(code[:2])] * _LETTER[code[2]]
    if code.isdigit():
        return int(code[:-1]) * 10 ** int(code[-1])
    raise ValueError(f"unknown marking {code!r}")
