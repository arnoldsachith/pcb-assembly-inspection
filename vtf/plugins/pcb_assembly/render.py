"""Render an assembled PCB from its spec. Pure drawing: no randomness, no AI.

Every part carries a `state`:
  ok | missing | reversed | rotated      and `dnp: True` for an unpopulated footprint
`code` is the marking actually printed on a resistor body (may differ from the BOM value).
Bridges live in spec["bridges"] as {"ref": "U1", "pins": [a, b]}.
"""
from __future__ import annotations

from ...core.domain import read_config

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .geometry import CHIP, body_size, pads_of, rot_point

FONTS = Path(__file__).resolve().parents[3] / "assets" / "fonts"
FONT_SILK = str(FONTS / "DejaVuSansCondensed-Bold.ttf")
FONT_MARK = str(FONTS / "DejaVuSansMono.ttf")

# black_enig was removed: black part bodies on black solder mask defeat the pixel checker (15/20 boards failed)
STYLES = read_config("pcb_assembly")["styles"]          # board colours live in domain.json
SOLDER, SOLDER_HI = (196, 199, 204), (246, 247, 249)
BLACK = (30, 30, 32)
FIXTURE = (70, 72, 76)
MARGIN = 3.0
SS = 3


class Canvas:
    def __init__(self, w_mm, h_mm, px_mm):
        self.k = px_mm * SS
        self.img = Image.new("RGB", (int((w_mm + 2 * MARGIN) * self.k), int((h_mm + 2 * MARGIN) * self.k)), FIXTURE)
        self.d = ImageDraw.Draw(self.img)
        self._fonts = {}

    def p(self, x, y):
        return ((x + MARGIN) * self.k, (y + MARGIN) * self.k)

    def rect(self, cx, cy, w, h, ang, fill, grow=0.0):
        w, h = w + 2 * grow, h + 2 * grow
        c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        pts = [(cx + dx * c - dy * s, cy + dx * s + dy * c)
               for dx, dy in [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]]
        self.d.polygon([self.p(x, y) for x, y in pts], fill=fill)

    def circle(self, cx, cy, r, fill):
        x, y = self.p(cx, cy)
        self.d.ellipse((x - r * self.k, y - r * self.k, x + r * self.k, y + r * self.k), fill=fill)

    def pie(self, cx, cy, r, a0, a1, fill):
        x, y = self.p(cx, cy)
        self.d.pieslice((x - r * self.k, y - r * self.k, x + r * self.k, y + r * self.k), a0, a1, fill=fill)

    def line(self, pts, w_mm, fill):
        self.d.line([self.p(x, y) for x, y in pts], fill=fill, width=max(1, int(w_mm * self.k)), joint="curve")

    def font(self, path, size_px):
        key = (path, size_px)
        if key not in self._fonts:
            self._fonts[key] = ImageFont.truetype(path, size_px)
        return self._fonts[key]

    def text(self, cx, cy, s, size_mm, ang, fill, font=FONT_SILK):
        f = self.font(font, max(6, int(size_mm * self.k)))
        l, t, r, b = f.getbbox(s)
        tile = Image.new("RGBA", (r - l + 8, b - t + 8), (0, 0, 0, 0))
        ImageDraw.Draw(tile).text((4 - l, 4 - t), s, font=f, fill=tuple(fill) + (255,))
        if ang % 360:
            tile = tile.rotate(-ang, expand=True, resample=Image.BICUBIC)
        x, y = self.p(cx, cy)
        self.img.paste(tile, (int(x - tile.width / 2), int(y - tile.height / 2)), tile)


def L(part, dx, dy):
    return rot_point(part, dx, dy)


def _joint(cv, part, dx, dy, w, h):
    a = part.get("rot", 0)
    cv.rect(*L(part, dx, dy), w, h, a, SOLDER)
    cv.rect(*L(part, dx, dy - h * 0.2), w * 0.7, h * 0.22, a, SOLDER_HI)


def draw_pads(cv, part, st):
    for dx, dy, pl, pw in pads_of(part):
        x, y = L(part, dx, dy)
        if part["kind"] == "tp":
            cv.circle(x, y, 0.95, st["mask"]); cv.circle(x, y, 0.7, st["pad"]); cv.circle(x - 0.18, y - 0.18, 0.25, st["pad_hi"])
            continue
        a = part.get("rot", 0)
        cv.rect(x, y, pl, pw, a, st["mask"], grow=0.12)
        cv.rect(x, y, pl, pw, a, st["pad"])
        cv.rect(*L(part, dx, dy - pw * 0.18), pl * 0.8, pw * 0.18, a, st["pad_hi"])


def draw_paste_only(cv, part):
    """A missing part leaves reflowed solder on bare pads."""
    for dx, dy, pl, pw in pads_of(part):
        cv.rect(*L(part, dx, dy), pl * 0.7, pw * 0.7, part.get("rot", 0), SOLDER)


def draw_body(cv, part):
    k, a = part["kind"], part.get("rot", 0)
    x, y = part["x"], part["y"]
    if k in ("res", "cap", "led"):
        bl, bw = CHIP[part["size"]][:2]
        for sx in (-1, 1):
            _joint(cv, part, sx * (bl / 2 + 0.05), 0, 0.3 if part["size"] == "0402" else 0.42, bw * 1.15)
        body = {"res": BLACK, "cap": (176, 146, 104), "led": (226, 232, 214)}[k]
        cv.rect(x, y, bl, bw, a, (205, 206, 208))
        cv.rect(x, y, bl * 0.72, bw, a, body)
        if k == "res" and part.get("code"):
            cv.text(x, y, part["code"], bw * 0.62, a if a % 180 == 0 else a, (232, 232, 232), FONT_MARK)
        if k == "cap":
            cv.rect(*L(part, 0, -bw * 0.25), bl * 0.6, bw * 0.15, a, (196, 168, 124))
        if k == "led":
            side = -1 if part["state"] != "reversed" else 1      # green cathode mark at -x when correct
            cv.rect(*L(part, side * bl * 0.22, 0), bl * 0.08, bw * 0.9, a, (40, 170, 70))
            cv.circle(x, y, bw * 0.22, (250, 240, 170))
    elif k == "tant":
        for sx in (-1, 1):
            _joint(cv, part, sx * 1.55, 0, 0.5, 1.25)
        cv.rect(x, y, 3.2, 1.6, a, (214, 152, 36))
        sx = 1 if part["state"] != "reversed" else -1            # band = POSITIVE end, at +x when correct
        cv.rect(*L(part, sx * 1.15, 0), 0.5, 1.6, a, (110, 62, 20))
        cv.text(*L(part, -sx * 0.15, 0), part.get("mark", "106"), 0.62, a, (60, 36, 10), FONT_MARK)
    elif k == "diode":
        for sx in (-1, 1):
            _joint(cv, part, sx * 1.55, 0, 0.45, 0.9)
        cv.rect(x, y, 2.7, 1.6, a, BLACK)
        sx = 1 if part["state"] != "reversed" else -1            # band = CATHODE, at +x when correct
        cv.rect(*L(part, sx * 0.95, 0), 0.35, 1.6, a, (170, 170, 172))
    elif k == "sot23":
        p = dict(part); p["rot"] = a + (180 if part["state"] == "rotated" else 0)
        for dx, dy, _, _ in pads_of(p):
            _joint(cv, p, dx, dy * 0.92, 0.42, 0.55)
            cv.rect(*L(p, dx, dy * 0.75), 0.38, 0.45, p["rot"], (180, 180, 182))
        cv.rect(x, y, 2.9, 1.3, p["rot"], BLACK)
        cv.text(x, y, part.get("mark", "1AM"), 0.55, p["rot"], (150, 150, 150), FONT_MARK)
    elif k == "soic8":
        for dx, dy, _, _ in pads_of(part):
            _joint(cv, part, dx * 1.03, dy, 0.9, 0.42)
            cv.rect(*L(part, dx * 0.86, dy), 1.0, 0.4, a, (182, 182, 184))
        cv.rect(x, y, 3.9, 4.9, a, BLACK)
        cv.circle(*L(part, -1.3, -1.8), 0.25, (70, 70, 74))
        cv.text(*L(part, 0, -0.3), part.get("mark", "LM358"), 0.6, a + 90, (150, 150, 150), FONT_MARK)
    elif k == "qfp48":
        for dx, dy, pl, pw in pads_of(part):
            horiz = pl > pw
            _joint(cv, part, dx * 1.03 if horiz else dx, dy if horiz else dy * 1.03, 0.75 if horiz else 0.22, 0.22 if horiz else 0.75)
            cv.rect(*L(part, dx * 0.9 if horiz else dx, dy if horiz else dy * 0.9), 0.9 if horiz else 0.2, 0.2 if horiz else 0.9, a, (182, 182, 184))
        cv.rect(x, y, 7.0, 7.0, a, (36, 36, 38))
        cv.circle(*L(part, -2.6, -2.6), 0.35, (62, 62, 66))
        for i, line in enumerate(part.get("mark", "STM32F103\nC8T6").split("\n")):
            cv.text(*L(part, 0, -0.5 + i * 1.1), line, 0.75, a, (150, 150, 152), FONT_MARK)
    elif k == "elec":
        for sx in (-1, 1):
            _joint(cv, part, sx * 2.35, 0, 0.9, 1.0)
        cv.rect(x, y, 5.3, 5.3, a, (24, 24, 26))
        cv.circle(x, y, 2.5, (176, 180, 186))
        neg = 180 if part["state"] != "reversed" else 0          # black arc = NEGATIVE, at -x when correct
        cv.pie(x, y, 2.5, neg - 45 + a, neg + 45 + a, (26, 26, 30))
        cv.circle(x, y, 1.85, (196, 200, 206))
        cv.circle(x + 0.5, y - 0.5, 0.6, (226, 228, 232))
    elif k == "xtal":
        for sx in (-1, 1):
            _joint(cv, part, sx * 5.2, 0, 1.4, 1.6)
        cv.rect(x, y, 11.4, 4.8, a, (186, 188, 192)); cv.rect(x, y, 10.6, 4.0, a, (206, 208, 212))
        cv.rect(*L(part, 0, -1.4), 10.0, 0.4, a, (232, 234, 238))
        cv.text(x, y + 0.4, part.get("mark", "8.000"), 1.2, a, (90, 90, 96), FONT_MARK)
    elif k == "header":
        cv.rect(x, y, 2 * 2.54, 5 * 2.54, a, (22, 22, 24))


def draw_header_pins(cv, part, st):
    for r in range(5):
        for c in range(2):
            px, py = L(part, (c - 0.5) * 2.54, (r - 2) * 2.54)
            if r == 0 and c == 0:
                cv.rect(px, py, 0.8, 0.8, 0, st["pad_hi"])
            else:
                cv.circle(px, py, 0.42, st["pad_hi"])
            cv.rect(px, py, 0.64, 0.64, 0, st["pad"])


def draw_silk(cv, part, st):
    k = part["kind"]
    S = st["silk"]
    w_body, h_body = body_size(part)
    if k == "qfp48":
        s = 5.2
        cv.line([L(part, -s, -s), L(part, -s + 1.4, -s)], 0.15, S)
        cv.line([L(part, -s, -s), L(part, -s, -s + 1.4)], 0.15, S)
        cv.circle(*L(part, -5.6, -5.6), 0.3, S)
    if k == "soic8":
        cv.circle(*L(part, -3.2, -3.0), 0.25, S)
    if k == "tant":
        cv.text(*L(part, 2.55, -0.05), "+", 1.0, 0, S)
    if k == "diode":
        cv.line([L(part, 2.3, -0.9), L(part, 2.3, 0.9)], 0.25, S)            # silk bar = cathode side (+x)
    if k == "led":
        cv.line([L(part, -1.35, -0.6), L(part, -1.35, 0.6)], 0.2, S)         # silk bar = cathode side (-x)
    if k == "elec":
        cv.text(*L(part, 3.3, -2.6), "+", 1.0, 0, S)                          # + side is +x
        cv.line([L(part, -2.9, -2.9), L(part, 2.9, -2.9)], 0.15, S)
        cv.line([L(part, -2.9, 2.9), L(part, 2.9, 2.9)], 0.15, S)
    if k == "sot23":
        cv.line([L(part, -1.7, -0.3), L(part, -1.7, 0.3)], 0.15, S)
        cv.line([L(part, 1.7, -0.3), L(part, 1.7, 0.3)], 0.15, S)
    if k == "header":
        cv.text(*L(part, -2.4, -6.4), "1", 0.9, 0, S)
    lx, ly = part["label"]
    cv.text(lx, ly, part["ref"], part.get("label_mm", 0.9), 0, S)


def draw_bridge(cv, part, pins):
    pads = pads_of(part)
    (x1, y1), (x2, y2) = rot_point(part, *pads[pins[0] - 1][:2]), rot_point(part, *pads[pins[1] - 1][:2])
    horiz_pad = pads[pins[0] - 1][2] > pads[pins[0] - 1][3]
    if horiz_pad:   # pins stacked vertically
        cv.rect((x1 + x2) / 2, (y1 + y2) / 2, 0.7, abs(y2 - y1) + 0.3, 0, SOLDER)
        cv.rect((x1 + x2) / 2 - 0.1, (y1 + y2) / 2, 0.25, abs(y2 - y1) * 0.8, 0, SOLDER_HI)
    else:
        cv.rect((x1 + x2) / 2, (y1 + y2) / 2, abs(x2 - x1) + 0.3, 0.7, 0, SOLDER)
        cv.rect((x1 + x2) / 2, (y1 + y2) / 2 - 0.1, abs(x2 - x1) * 0.8, 0.25, 0, SOLDER_HI)


def render(board: dict, px_mm: int = 22, style: str = "green_enig") -> Image.Image:
    st = STYLES[style]
    W, H = board["w"], board["h"]
    cv = Canvas(W, H, px_mm)
    cv.rect(W / 2, H / 2, W + 0.3, H + 0.3, 0, (176, 160, 110))
    cv.rect(W / 2, H / 2, W, H, 0, st["mask"])
    cv.rect(W / 2, H / 2, W - 3.0, H - 3.0, 0, st["mask_cu"])
    for t in board.get("traces", []):
        cv.line(t, 0.75, st["mask"])
    for t in board.get("traces", []):
        cv.line(t, 0.3, st["mask_cu"])
    for vx, vy in board.get("vias", []):
        cv.circle(vx, vy, 0.5, st["mask"]); cv.circle(vx, vy, 0.37, st["mask_cu"]); cv.circle(vx, vy, 0.16, (20, 24, 22))
    for hx, hy in [(2.2, 2.2), (W - 2.2, 2.2), (2.2, H - 2.2), (W - 2.2, H - 2.2)]:
        cv.circle(hx, hy, 1.6, st["mask"]); cv.circle(hx, hy, 1.4, st["pad"]); cv.circle(hx, hy, 0.9, FIXTURE)
    parts = board["parts"]
    for p in parts:
        if p["kind"] != "header":
            draw_pads(cv, p, st)
    for p in parts:
        draw_silk(cv, p, st)
    for p in parts:
        if p["kind"] == "header":
            draw_body(cv, p); draw_header_pins(cv, p, st)
        elif p.get("dnp") and p["state"] != "extra":
            continue
        elif p["state"] == "missing":
            draw_paste_only(cv, p)
        else:
            draw_body(cv, p)
    by_ref = {p["ref"]: p for p in parts}
    for b in board.get("bridges", []):
        draw_bridge(cv, by_ref[b["ref"]], b["pins"])
    cv.text(W / 2, H - 1.0, board.get("name", "VTF-AOI"), 0.9, 0, st["silk"])
    img = cv.img.resize((cv.img.width // SS, cv.img.height // SS), Image.LANCZOS)
    return img
