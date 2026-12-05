"""Footprint geometry (mm) for every package, shared by the renderer and the pixel checker.

Dimensions follow the standard packages: 0402/0603/0805 chips, SOD-123, tantalum case A,
SOT-23, SOIC-8, QFP-48 (0.5 mm pitch), 5 mm SMD electrolytic, HC-49/SMD crystal, 2.54 mm header.
This is CAD knowledge (like an AOI machine's CAD import), never the defect list.
"""
from __future__ import annotations

import math

CHIP = {"0402": (1.0, 0.5, 0.55, 0.5, 0.50), "0603": (1.6, 0.8, 0.8, 0.9, 0.80), "0805": (2.0, 1.25, 1.0, 1.35, 0.95)}
#        size: body_len, body_wid, pad_len, pad_wid, pad_x

BODY = {  # body length x width (mm) before rotation
    "tant": (3.2, 1.6), "diode": (2.7, 1.6), "sot23": (2.9, 1.3), "soic8": (3.9, 4.9),
    "qfp48": (7.0, 7.0), "elec": (5.3, 5.3), "xtal": (11.4, 4.8), "tp": (1.4, 1.4),
}

EXTENT = {  # total footprint incl. pads + silk (mm) before rotation, used for placement
    "0402": (2.2, 1.0), "0603": (3.0, 1.4), "0805": (3.6, 1.8), "tant": (5.6, 2.2), "diode": (4.9, 2.0),
    "sot23": (3.6, 3.4), "soic8": (7.4, 5.6), "qfp48": (11.8, 11.8), "elec": (6.6, 6.6), "xtal": (14.0, 5.2),
    "header": (5.6, 13.2), "tp": (2.0, 2.0),
}

POLARIZED = {"diode", "tant", "led", "elec"}


def rot_point(part, dx, dy):
    a = math.radians(part.get("rot", 0))
    c, s = math.cos(a), math.sin(a)
    return part["x"] + dx * c - dy * s, part["y"] + dx * s + dy * c


def body_size(part):
    k = part["kind"]
    if k in ("res", "cap", "led"):
        bl, bw = CHIP[part["size"]][:2]
        return bl, bw
    if k == "header":
        return 2 * 2.54, 5 * 2.54
    return BODY[k]


def extent(part):
    k = part["kind"]
    key = part["size"] if k in ("res", "cap", "led") else k
    w, h = EXTENT[key]
    if part.get("rot", 0) % 180 == 90:
        w, h = h, w
    return w, h


def pads_of(part):
    """List of (dx, dy, pad_len, pad_wid) in part-local mm."""
    k = part["kind"]
    if k in ("res", "cap", "led"):
        bl, bw, pl, pw, px = CHIP[part["size"]]
        return [(-px, 0, pl, pw), (px, 0, pl, pw)]
    if k == "tant":
        return [(-1.4, 0, 1.2, 1.3), (1.4, 0, 1.2, 1.3)]
    if k == "diode":
        return [(-1.65, 0, 0.9, 1.2), (1.65, 0, 0.9, 1.2)]
    if k == "sot23":
        return [(-0.95, 1.1, 0.6, 0.9), (0.95, 1.1, 0.6, 0.9), (0, -1.1, 0.6, 0.9)]
    if k == "soic8":
        out = [(-2.7, -1.905 + i * 1.27, 1.5, 0.6) for i in range(4)]
        out += [(2.7, 1.905 - i * 1.27, 1.5, 0.6) for i in range(4)]
        return out
    if k == "qfp48":
        out = []
        for i in range(12):
            out.append((-4.25, -2.75 + i * 0.5, 1.4, 0.28))
        for i in range(12):
            out.append((-2.75 + i * 0.5, 4.25, 0.28, 1.4))
        for i in range(12):
            out.append((4.25, 2.75 - i * 0.5, 1.4, 0.28))
        for i in range(12):
            out.append((2.75 - i * 0.5, -4.25, 0.28, 1.4))
        return out
    if k == "elec":
        return [(-2.0, 0, 2.2, 1.6), (2.0, 0, 2.2, 1.6)]
    if k == "xtal":
        return [(-4.75, 0, 5.5, 2.0), (4.75, 0, 5.5, 2.0)]
    if k == "tp":
        return [(0, 0, 1.4, 1.4)]
    return []


def ic_side_pairs(part):
    """Adjacent pin pairs on the same side of an IC (1-based pin numbers), for bridge planting/checking."""
    if part["kind"] == "soic8":
        return [(1, 2), (2, 3), (3, 4), (5, 6), (6, 7), (7, 8)]
    if part["kind"] == "qfp48":
        pairs = []
        for side in range(4):
            for i in range(11):
                a = side * 12 + i + 1
                pairs.append((a, a + 1))
        return pairs
    return []
