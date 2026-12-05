"""Seeded board sampler: parts list -> placed layout -> reference board + inspected board with defects.

Difficulty is set by reasoning dials only (the image stays equally clear at every level):
  n_parts, n_defects, defect types allowed, resistor marking scheme (3-digit vs EIA-96),
  reference mode (reference image vs text parts list).
"""
from __future__ import annotations

from ...core.domain import read_config

import copy

from ...core.records import rng_for
from .geometry import extent, ic_side_pairs, pads_of, rot_point

# ---------------------------------------------------------------- difficulty levels (dials)
LEVELS = read_config("pcb_assembly")["levels"]          # difficulty dials live in domain.json

# ---------------------------------------------------------------- resistor values and markings
E96 = [100, 102, 105, 107, 110, 113, 115, 118, 121, 124, 127, 130, 133, 137, 140, 143, 147, 150, 154, 158, 162, 165,
       169, 174, 178, 182, 187, 191, 196, 200, 205, 210, 215, 221, 226, 232, 237, 243, 249, 255, 261, 267, 274, 280,
       287, 294, 301, 309, 316, 324, 332, 340, 348, 357, 365, 374, 383, 392, 402, 412, 422, 432, 442, 453, 464, 475,
       487, 499, 511, 523, 536, 549, 562, 576, 590, 604, 619, 634, 649, 665, 681, 698, 715, 732, 750, 768, 787, 806,
       825, 845, 866, 887, 909, 931, 953, 976]
EIA_MULT = {"A": 1, "B": 10, "C": 100, "D": 1000, "E": 10000}
E12_2DIGIT = [10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82]


def code_3digit(m, e):
    return f"{m}{e}", m * 10 ** e


def code_eia96(idx, letter):
    return f"{idx + 1:02d}{letter}", E96[idx] * EIA_MULT[letter]


def random_value(rng, scheme):
    if scheme == "eia96":
        idx, letter = rng.randrange(96), rng.choice("ABCD")
        return code_eia96(idx, letter)
    return code_3digit(rng.choice(E12_2DIGIT), rng.randint(1, 4))


def fmt_ohms(v):
    if v >= 1e6:
        return f"{v / 1e6:g} MOhm"
    if v >= 1e3:
        return f"{v / 1e3:g} kOhm"
    return f"{v:g} Ohm"


# ---------------------------------------------------------------- parts list
def sample_parts(rng, n_parts, scheme):
    big = [{"kind": "qfp48", "mark": "STM32F103\nC8T6"}]
    if n_parts >= 18:
        big.append({"kind": "soic8", "mark": rng.choice(["LM358", "NE555", "24C02"])})
    if n_parts >= 18:
        big.append({"kind": "xtal", "mark": rng.choice(["8.000", "16.000", "12.000"])})
    if n_parts >= 26:
        big.append({"kind": "elec"})
    if n_parts >= 26:
        big.append({"kind": "header"})
    small = []
    pool = (["res0603"] * 5 + ["res0805"] * 3 + ["res0402"] * 2 + ["cap0402"] * 3 + ["cap0603"] * 2 +
            ["diode"] * 2 + ["tant"] * 2 + ["led"] + ["sot23"] + ["tp"])
    must = ["res0603", "res0805", "diode", "tant", "sot23", "led"]
    while len(big) + len(small) < n_parts:
        small.append(must.pop(0) if must else rng.choice(pool))
    parts = list(big)
    for s in small:
        if s.startswith("res"):
            size = s[3:]
            p = {"kind": "res", "size": size}
            if size != "0402":
                code, val = random_value(rng, scheme if size == "0603" else "3digit")
                p.update(code=code, value_ohms=val)
            parts.append(p)
        elif s.startswith("cap"):
            parts.append({"kind": "cap", "size": s[3:]})
        elif s == "led":
            parts.append({"kind": "led", "size": "0603"})
        else:
            parts.append({"kind": s})
    return parts


def designate(parts):
    count = {}
    prefix = {"res": "R", "cap": "C", "tant": "C", "elec": "C", "diode": "D", "led": "LED", "sot23": "Q",
              "soic8": "U", "qfp48": "U", "xtal": "Y", "header": "J", "tp": "TP"}
    order = ["qfp48", "soic8", "xtal", "header", "elec", "tant", "cap", "res", "diode", "led", "sot23", "tp"]
    for kind in order:
        for p in parts:
            if p["kind"] == kind:
                pre = prefix[kind]
                count[pre] = count.get(pre, 0) + 1
                p["ref"] = f"{pre}{count[pre]}"


def place(rng, parts, width):
    """Skyline packing on a 0.5 mm raster, big parts first. Each part reserves a label strip above it.
    Returns the board height."""
    for p in parts:
        p["rot"] = rng.choice([0, 90]) if p["kind"] in ("res", "cap", "led", "diode", "tant") else 0
    big = [p for p in parts if p["kind"] in ("qfp48", "soic8", "xtal", "header", "elec")]
    small = [p for p in parts if p not in big]
    rng.shuffle(small)
    step, left, top, gap, label_h = 0.5, 4.5, 4.5, 1.8, 1.5
    cols = int((width - 2 * left) / step)
    sky = [top] * cols
    for p in big + small:
        w, h = extent(p)
        wc = int((w + gap) / step + 0.999)
        best = None
        for c0 in range(0, cols - wc + 1):
            y = max(sky[c0:c0 + wc])
            if best is None or y < best[0] - 1e-9:
                best = (y, c0)
        y, c0 = best
        x = left + c0 * step
        p["x"], p["y"] = x + w / 2, y + label_h + h / 2
        p["label"] = (p["x"], y + 0.65)
        for c in range(c0, c0 + wc):
            sky[c] = y + label_h + h + gap
    return max(sky) + 3.0


def decorate(rng, board):
    """Fan-out traces + vias around the chips only (realism; they carry no meaning in any question)."""
    traces, vias = [], []
    for p in board["parts"]:
        if p["kind"] not in ("qfp48", "soic8"):
            continue
        pads = pads_of(p)
        step = 3 if p["kind"] == "qfp48" else 1
        for dx, dy, pl, pw in pads[::step]:
            if dy < -abs(dx):                      # keep the side under the label free
                continue
            x0, y0 = rot_point(p, dx, dy)
            out = 1.5
            ox, oy = (out if dx > 0 else -out, 0) if abs(dx) > abs(dy) else (0, out if dy > 0 else -out)
            x1, y1 = rot_point(p, dx + ox, dy + oy)
            traces.append([(x0, y0), (x1, y1)]); vias.append((x1, y1))
    board["traces"], board["vias"] = traces, vias


# ---------------------------------------------------------------- defects
def plant_defects(rng, board, cfg):
    """Return (inspected_board, defects). defects = [{"ref", "type", ...detail}] -- the answer key."""
    bad = copy.deepcopy(board)
    by_ref = {p["ref"]: p for p in bad["parts"]}
    lo, hi = cfg["n_defects"]
    n = rng.randint(lo, hi)
    defects, used = [], set()
    eligible = {
        "missing": lambda p: p["kind"] in ("res", "cap", "diode", "tant", "led", "sot23") and not p.get("dnp"),
        "reversed_polarity": lambda p: p["kind"] in ("diode", "tant", "led", "elec"),
        "wrong_value": lambda p: p["kind"] == "res" and p.get("code") and not p.get("dnp"),
        "solder_bridge": lambda p: p["kind"] in ("qfp48", "soic8"),
        "rotated": lambda p: p["kind"] == "sot23",
        "extra_part": lambda p: p.get("dnp") and not p.get("keep_empty"),
    }
    tries = 0
    while len(defects) < n and tries < 200:
        tries += 1
        typ = rng.choice(cfg["types"])
        cands = [p for p in bad["parts"] if eligible[typ](p) and p["ref"] not in used]
        if not cands:
            continue
        p = rng.choice(cands)
        used.add(p["ref"])
        d = {"ref": p["ref"], "type": typ}
        if typ == "missing":
            p["state"] = "missing"
        elif typ == "reversed_polarity":
            p["state"] = "reversed"
        elif typ == "rotated":
            p["state"] = "rotated"
        elif typ == "extra_part":
            p["state"] = "extra"
        elif typ == "wrong_value":
            scheme = "eia96" if (p["size"] == "0603" and cfg["codes"] == "eia96") else "3digit"
            while True:
                code, val = random_value(rng, scheme)
                if abs(val - p["value_ohms"]) / p["value_ohms"] > 0.05:
                    break
            p["code"] = code
            d.update(marked_code=code, marked_ohms=val, expected_ohms=p["value_ohms"])
        elif typ == "solder_bridge":
            pins = list(rng.choice(ic_side_pairs(p)))
            bad["bridges"].append({"ref": p["ref"], "pins": pins})
            d.update(pins=pins)
        defects.append(d)
    defects.sort(key=lambda d: d["ref"])
    return bad, defects


def make_board(seed: int, level: int):
    cfg = LEVELS[level]
    rng = rng_for("pcb_assembly", seed, level)
    parts = sample_parts(rng, cfg["n_parts"], cfg["codes"])
    designate(parts)
    for p in parts:
        p["state"] = "ok"
    # some 0603/0402 resistor footprints are deliberately unpopulated (DNP) on the reference
    # (every level has at least one that always stays empty -- "keep_empty" -- so "list the empty footprints"
    #  never has the guessable answer [], even when extra parts are planted on the others)
    res = [p for p in parts if p["kind"] == "res" and p["size"] in ("0603", "0402")]
    if res:
        chosen = rng.sample(res, min(3 if "extra_part" in cfg["types"] else 1, len(res)))
        chosen[0]["keep_empty"] = True
        for p in chosen:
            p["dnp"] = True
            if p["size"] == "0603" and "code" not in p:
                code, val = random_value(rng, "3digit"); p.update(code=code, value_ohms=val)
    h = place(rng, parts, cfg["width"])
    board = {"w": float(cfg["width"]), "h": round(h, 2), "parts": parts, "bridges": [],
             "name": f"VTF-AOI  L{level}  S{seed}"}
    decorate(rng, board)
    inspected, defects = plant_defects(rng, board, cfg)
    return cfg, board, inspected, defects


def parts_list_text(board):
    """Text parts list (BOM + placement notes) used when the reference image is withheld (level 5)."""
    lines = []
    for p in sorted(board["parts"], key=lambda p: p["ref"]):
        k = p["kind"]
        if p.get("dnp"):
            lines.append(f"{p['ref']}: do not populate (pads must stay empty)")
        elif k == "res":
            val = f"{fmt_ohms(p['value_ohms'])}, marked {p['code']}" if p.get("code") else "unmarked"
            lines.append(f"{p['ref']}: resistor {p['size']}, {val}")
        elif k == "cap":
            lines.append(f"{p['ref']}: ceramic capacitor {p['size']}")
        elif k == "tant":
            lines.append(f"{p['ref']}: tantalum capacitor, positive end toward the '+' on the silkscreen")
        elif k == "elec":
            lines.append(f"{p['ref']}: electrolytic capacitor, positive side toward the '+' on the silkscreen")
        elif k == "diode":
            lines.append(f"{p['ref']}: diode SOD-123, cathode toward the silkscreen bar")
        elif k == "led":
            lines.append(f"{p['ref']}: LED 0603, cathode toward the silkscreen bar")
        elif k == "sot23":
            lines.append(f"{p['ref']}: transistor SOT-23, single lead toward the top edge of the footprint")
        elif k == "qfp48":
            lines.append(f"{p['ref']}: microcontroller QFP-48")
        elif k == "soic8":
            lines.append(f"{p['ref']}: {p.get('mark', 'IC')} SOIC-8")
        elif k == "xtal":
            lines.append(f"{p['ref']}: crystal {p.get('mark')} MHz")
        elif k == "header":
            lines.append(f"{p['ref']}: 2x5 pin header")
        elif k == "tp":
            lines.append(f"{p['ref']}: test point (bare pad)")
    return "\n".join(lines)
