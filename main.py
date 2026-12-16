#!/usr/bin/env python3
"""Sofa Fluff Denial - editorial cartoon, pure stdlib, deterministic.

Default: writes /output/entry.png (1024x1024).
Local use:  python3 main.py [output_path] [variant A|B|C|D]
"""
import math
import os
import struct
import sys
import zlib

W = 1024
SS = 2  # supersampling factor, box-downsampled for anti-aliasing

# ---------- palette ----------
INK = (58, 32, 24)          # very dark warm brown outline
WALL = (246, 231, 205)
WALL_SH = (238, 218, 186)
FLOOR = (176, 122, 74)
FLOOR_D = (150, 100, 58)
RUG = (216, 164, 65)
RUG_D = (192, 140, 48)
BURG = (122, 32, 52)
BURG_L = (150, 48, 70)
BURG_D = (88, 20, 38)
CRATER = (52, 14, 26)
GOLD = (238, 172, 66)
GOLD_L = (250, 198, 102)
GOLD_D = (198, 124, 40)
EAR = (184, 106, 34)
CREAM = (255, 240, 214)
FLUFF = (255, 248, 232)
FLUFF_SH = (238, 220, 192)
TEAL = (38, 128, 128)
PINK = (226, 140, 140)
BROWN_EYE = (92, 52, 26)
BLACK = (34, 24, 22)
WHITE = (255, 255, 255)


class Canvas:
    def __init__(self):
        self.w = W * SS
        self.h = W * SS
        self.buf = bytearray(self.w * self.h * 3)

    # -- low level span fill (design coords already scaled) --
    def _span(self, y, x0, x1, color):
        if y < 0 or y >= self.h:
            return
        if x0 < 0:
            x0 = 0
        if x1 >= self.w:
            x1 = self.w - 1
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        self.buf[i:i + n * 3] = bytes(color) * n

    def fill_all(self, color):
        self.buf[:] = bytes(color) * (self.w * self.h)

    def rect(self, x0, y0, x1, y1, color):
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self._span(y, int(x0 * SS), int(x1 * SS), color)

    def ellipse(self, cx, cy, rx, ry, color):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if t < -1.0 or t > 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            self._span(y, int(cx - dx), int(cx + dx), color)

    def ellipse_o(self, cx, cy, rx, ry, color, ow=5, oc=INK):
        self.ellipse(cx, cy, rx + ow, ry + ow, oc)
        self.ellipse(cx, cy, rx, ry, color)

    def circle(self, cx, cy, r, color):
        self.ellipse(cx, cy, r, r, color)

    def poly(self, pts, color):
        sp = [(x * SS, y * SS) for x, y in pts]
        ys = [p[1] for p in sp]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(sp)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x_a, y_a = sp[i]
                x_b, y_b = sp[(i + 1) % n]
                if (y_a <= y < y_b) or (y_b <= y < y_a):
                    xs.append(x_a + (y - y_a) * (x_b - x_a) / (y_b - y_a))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, int(xs[i]), int(xs[i + 1]), color)

    def line(self, p1, p2, width, color):
        (x1, y1), (x2, y2) = p1, p2
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / ln * width / 2.0, dx / ln * width / 2.0
        self.poly([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                   (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)], color)
        self.circle(x1, y1, width / 2.0, color)
        self.circle(x2, y2, width / 2.0, color)

    def poly_o(self, pts, color, ow=5, oc=INK):
        self.poly(pts, color)
        n = len(pts)
        for i in range(n):
            self.line(pts[i], pts[(i + 1) % n], ow * 2, oc)
        # refill interior so outline sits on the edge, not inside
        self.poly(pts, color)

    def rrect_pts(self, x0, y0, x1, y1, r, steps=7):
        pts = []
        corners = [(x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                    (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)]
        for cx, cy, a0 in corners:
            for i in range(steps + 1):
                a = math.radians(a0 + 90.0 * i / steps)
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        return pts

    def rrect(self, x0, y0, x1, y1, r, color, ow=0, oc=INK):
        if ow:
            self.poly(self.rrect_pts(x0 - ow, y0 - ow, x1 + ow, y1 + ow, r + ow), oc)
        self.poly(self.rrect_pts(x0, y0, x1, y1, r), color)

    def curve(self, pts, width, color, samples=40):
        # Catmull-Rom through pts
        ext = [pts[0]] + list(pts) + [pts[-1]]
        prev = None
        for s in range(len(ext) - 3):
            p0, p1, p2, p3 = ext[s], ext[s + 1], ext[s + 2], ext[s + 3]
            for i in range(samples // max(1, len(pts) - 1) + 1):
                t = i / float(samples // max(1, len(pts) - 1) + 1)
                t2, t3 = t * t, t * t * t
                x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                           (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                           (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
                y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                           (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                           (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
                if prev is not None:
                    self.line(prev, (x, y), width, color)
                prev = (x, y)

    def blob(self, cx, cy, rx, ry, wobble, phase, color, ow=0, oc=INK):
        pts = []
        for i in range(48):
            a = 2 * math.pi * i / 48
            k = 1.0 + wobble * math.sin(5 * a + phase) + 0.5 * wobble * math.sin(9 * a + phase * 2)
            pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
        if ow:
            big = [(cx + (x - cx) * (1 + ow / max(rx, ry)),
                    cy + (y - cy) * (1 + ow / max(rx, ry))) for x, y in pts]
            self.poly(big, oc)
        self.poly(pts, color)

    def puff(self, cx, cy, r, ow=4):
        """Cluster of circles = cotton stuffing puff."""
        lobes = [(0, 0, 1.0), (-0.62, 0.18, 0.66), (0.62, 0.15, 0.7),
                 (-0.3, -0.45, 0.62), (0.34, -0.42, 0.6), (0, 0.42, 0.72)]
        for dx, dy, k in lobes:
            self.circle(cx + dx * r, cy + dy * r, r * k + ow, INK)
        for dx, dy, k in lobes:
            self.circle(cx + dx * r, cy + dy * r, r * k, FLUFF)
        # soft shading crescent
        self.ellipse(cx + r * 0.25, cy + r * 0.55, r * 0.55, r * 0.3, FLUFF_SH)
        self.ellipse(cx - r * 0.2, cy - r * 0.25, r * 0.5, r * 0.32, WHITE)

    def downsample(self):
        src, w = self.buf, self.w
        out = bytearray(W * W * 3)
        row = w * 3
        for y in range(W):
            a = (2 * y) * row
            b = a + row
            o = y * W * 3
            for x in range(W):
                i = a + x * 6
                j = b + x * 6
                out[o] = (src[i] + src[i + 3] + src[j] + src[j + 3]) >> 2
                out[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1] + src[j + 4]) >> 2
                out[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2] + src[j + 5]) >> 2
                o += 3
        return bytes(out)


def write_png(path, rgb):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    raw = bytearray()
    stride = W * 3
    for y in range(W):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


# ================= scene pieces =================

def background(c):
    c.fill_all(WALL)
    # subtle wall panels
    for x in (150, 874):
        c.rrect(x - 95, 60, x + 95, 430, 14, WALL_SH)
        c.rrect(x - 82, 73, x + 82, 417, 10, WALL)
    # floor
    c.rect(0, 812, W, W, FLOOR)
    for i, y in enumerate(range(812, W, 54)):
        c.line((0, y), (W, y), 4, FLOOR_D)
        for x in range((i % 2) * 170 + 90, W, 340):
            c.line((x, y), (x - 26, y + 54), 4, FLOOR_D)
    c.rect(0, 796, W, 814, (252, 244, 226))
    c.line((0, 796), (W, 796), 5, INK)
    # rug
    c.ellipse_o(512, 946, 446, 92, RUG, ow=5)
    c.ellipse(512, 946, 392, 72, RUG_D)
    c.ellipse(512, 946, 340, 54, RUG)


def explosion(c, cx, cy, r_out, r_in, spikes=15):
    pts = []
    for i in range(spikes * 2):
        a = math.pi * i / spikes - math.pi / 2
        r = r_out if i % 2 == 0 else r_in
        # squash vertically a touch so it hugs the sofa
        pts.append((cx + r * math.cos(a), cy + r * 0.86 * math.sin(a)))
    c.poly_o(pts, FLUFF, ow=4)
    # (flat halo fill: puff tips + crown carry the stuffing texture)
    # stuffing puffs riding the spike tips
    for i in range(0, spikes * 2, 2):
        a = math.pi * i / spikes - math.pi / 2
        if math.sin(a) > 0.55:
            continue  # lower spikes hide behind the seat
        px = cx + r_out * 0.94 * math.cos(a)
        py = cy + r_out * 0.86 * 0.94 * math.sin(a)
        c.puff(px, py, 30)


def sofa(c, top=372):
    # backrest
    c.rrect(118, top, 906, 716, 86, BURG, ow=6)
    c.rrect(150, top + 30, 874, 690, 64, BURG_L)
    # back cushion seams
    for x in (372, 652):
        c.line((x, top + 44), (x, 672), 6, BURG_D)
    # seat cushions: sides neat, centre is the crater (drawn later)
    c.rrect(178, 656, 398, 792, 34, BURG_L, ow=6)
    c.rrect(626, 656, 846, 792, 34, BURG_L, ow=6)
    c.rrect(196, 672, 380, 742, 26, (166, 62, 84))
    c.rrect(644, 672, 828, 742, 26, (166, 62, 84))
    # base
    c.rrect(150, 770, 874, 884, 40, BURG, ow=6)
    c.line((170, 806), (854, 806), 5, BURG_D)
    # arms
    c.rrect(66, 540, 216, 880, 62, BURG, ow=6)
    c.rrect(808, 540, 958, 880, 62, BURG, ow=6)
    c.rrect(88, 562, 196, 700, 44, BURG_L)
    c.rrect(828, 562, 936, 700, 44, BURG_L)
    # feet
    for x in (150, 838):
        c.rrect(x, 876, x + 40, 916, 8, INK)
    # one neat teal throw pillow, left, untouched (storytelling contrast)
    c.poly_o([(196, 560), (318, 528), (348, 648), (224, 682)], TEAL, ow=5)
    c.poly([(224, 578), (306, 556), (328, 634), (244, 658)], (52, 152, 152))
    c.circle(276, 606, 11, RUG)


def crater(c, cx=512, cy=762, rx=276, ry=122):
    # jagged dark hole
    pts = []
    for i in range(26):
        a = 2 * math.pi * i / 26
        k = 1.0 + (0.16 if i % 2 == 0 else -0.10) + 0.05 * math.sin(3 * a)
        pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
    c.poly_o(pts, CRATER, ow=5)
    # peeled fabric flaps
    flaps = [((300, 706), (238, 648), (352, 668)),
             ((724, 706), (790, 644), (674, 664)),
             ((392, 850), (340, 916), (470, 876)),
             ((636, 850), (692, 914), (556, 876))]
    for f in flaps:
        c.poly_o(list(f), BURG_L, ow=4)
    # stuffing spilling over the rim
    for (x, y, r) in [(318, 742, 44), (706, 742, 46), (392, 828, 40),
                      (640, 830, 42), (512, 856, 38), (262, 800, 34),
                      (764, 798, 34)]:
        c.puff(x, y, r)


def paw(c, cx, cy, r, flip=1):
    """Front paw facing viewer with toe beans."""
    c.ellipse_o(cx, cy, r * 0.92, r * 1.05, CREAM, ow=5)
    c.ellipse(cx, cy + r * 0.34, r * 0.46, r * 0.36, PINK)       # main pad
    for dx, dy in [(-0.52, -0.42), (0, -0.58), (0.52, -0.42)]:  # toe beans
        c.ellipse(cx + dx * r * flip, cy + dy * r, r * 0.2, r * 0.26, PINK)


def ear(c, side, hx, hy, s):
    """Floppy ear, side=-1 left / +1 right."""
    pts = [(hx + side * 116 * s, hy - 122 * s),
           (hx + side * 184 * s, hy - 96 * s),
           (hx + side * 224 * s, hy - 28 * s),
           (hx + side * 232 * s, hy + 58 * s),
           (hx + side * 214 * s, hy + 142 * s),
           (hx + side * 172 * s, hy + 192 * s),
           (hx + side * 124 * s, hy + 188 * s),
           (hx + side * 104 * s, hy + 96 * s),
           (hx + side * 102 * s, hy - 20 * s)]
    c.poly_o(pts, EAR, ow=5)
    inner = [(hx + side * 150 * s, hy - 60 * s),
             (hx + side * 196 * s, hy - 10 * s),
             (hx + side * 188 * s, hy + 110 * s),
             (hx + side * 142 * s, hy + 140 * s),
             (hx + side * 128 * s, hy + 40 * s)]
    c.poly(inner, GOLD_D)


def face(c, hx, hy, s, glance=0, lids=0.0, smile=1.0):
    # muzzle
    c.ellipse(hx, hy + 86 * s, 118 * s, 84 * s, CREAM)
    c.ellipse(hx - 108 * s, hy + 62 * s, 52 * s, 44 * s, GOLD_L)
    c.ellipse(hx + 108 * s, hy + 62 * s, 52 * s, 44 * s, GOLD_L)
    # eyes: wide, innocent
    for side in (-1, 1):
        ex = hx + side * 84 * s
        ey = hy - 18 * s
        c.ellipse_o(ex, ey, 40 * s, 48 * s, WHITE, ow=4)
        ix = ex + glance * 14 * s
        c.ellipse(ix, ey + 4 * s, 25 * s, 31 * s, BROWN_EYE)
        c.ellipse(ix, ey + 6 * s, 14 * s, 18 * s, BLACK)
        c.circle(ix - 8 * s, ey - 8 * s, 8 * s, WHITE)
        c.circle(ix + 9 * s, ey + 14 * s, 4.5 * s, WHITE)
        if lids > 0:  # heavy relaxed lids (variant C)
            c.ellipse(ex, ey - 40 * s + lids * 26 * s, 42 * s, 30 * s, GOLD)
            c.curve([(ex - 38 * s, ey - 14 * s + lids * 22 * s),
                     (ex, ey - 2 * s + lids * 22 * s),
                     (ex + 38 * s, ey - 14 * s + lids * 22 * s)], 6 * s, INK)
    # raised brows
    for side in (-1, 1):
        bx = hx + side * 84 * s
        c.curve([(bx - 38 * s, hy - 80 * s), (bx, hy - 102 * s),
                 (bx + 38 * s, hy - 80 * s)], 10 * s, EAR)
    # nose: big, glossy
    c.ellipse_o(hx, hy + 52 * s, 56 * s, 42 * s, BLACK, ow=4)
    c.ellipse(hx - 20 * s, hy + 38 * s, 17 * s, 10 * s, (120, 110, 108))
    c.circle(hx - 24 * s, hy + 34 * s, 6 * s, WHITE)
    # small innocent smile
    c.curve([(hx, hy + 92 * s), (hx, hy + 106 * s)], 6 * s, INK)
    c.curve([(hx - 46 * s, hy + 104 * s), (hx - 20 * s, hy + (104 + 20 * smile) * s),
             (hx, hy + 108 * s), (hx + 20 * s, hy + (104 + 20 * smile) * s),
             (hx + 46 * s, hy + 104 * s)], 7 * s, INK)
    # tongue tip peeking (charm)
    if smile > 0.5:
        c.ellipse_o(hx + 16 * s, hy + 128 * s, 17 * s, 13 * s, PINK, ow=3)


def head(c, hx, hy, s, glance=0, lids=0.0, smile=1.0):
    ear(c, -1, hx, hy, s)
    ear(c, 1, hx, hy, s)
    c.ellipse_o(hx, hy, 196 * s, 178 * s, GOLD, ow=6)
    # forehead highlight + cheek shading
    c.ellipse(hx - 60 * s, hy - 96 * s, 96 * s, 58 * s, GOLD_L)
    c.ellipse(hx, hy + 130 * s, 130 * s, 58 * s, GOLD_L)
    face(c, hx, hy, s, glance=glance, lids=lids, smile=smile)


def crown(c, hx, hy, s):
    """Tilted fluff crown + tufts."""
    c.puff(hx - 66 * s, hy - 168 * s, 52 * s)
    c.puff(hx + 6 * s, hy - 196 * s, 60 * s)
    c.puff(hx + 76 * s, hy - 158 * s, 44 * s)
    c.puff(hx - 178 * s, hy + 178 * s, 27 * s)   # tuft on left ear tip


def dog_sitting(c, pose="shrug", s=1.0, cy_off=0):
    cx = 512
    # tail curling out on the right
    c.curve([(cx + 150 * s, 812 + cy_off), (cx + 300 * s, 826 + cy_off),
             (cx + 348 * s, 742 + cy_off), (cx + 316 * s, 668 + cy_off)], 58 * s, INK)
    c.curve([(cx + 150 * s, 812 + cy_off), (cx + 300 * s, 826 + cy_off),
             (cx + 348 * s, 742 + cy_off), (cx + 316 * s, 668 + cy_off)], 42 * s, GOLD)
    c.puff(cx + 312 * s, 656 + cy_off, 34 * s)
    # haunches
    c.ellipse_o(cx - 168 * s, 792 + cy_off, 96 * s, 104 * s, GOLD, ow=6)
    c.ellipse_o(cx + 168 * s, 792 + cy_off, 96 * s, 104 * s, GOLD, ow=6)
    # body, chest puffed
    c.ellipse_o(cx, 668 + cy_off, 188 * s, 206 * s, GOLD, ow=6)
    c.ellipse(cx, 716 + cy_off, 122 * s, 152 * s, CREAM)
    c.ellipse(cx - 66 * s, 560 + cy_off, 84 * s, 96 * s, GOLD_L)
    # hind paws
    for side in (-1, 1):
        px = cx + side * 176 * s
        c.ellipse_o(px, 884 + cy_off, 66 * s, 40 * s, CREAM, ow=5)
        for dx in (-30, 0, 30):
            c.line((px + dx * s, 858 + cy_off), (px + dx * s, 880 + cy_off), 5, INK)

    if pose == "shrug":
        # both front legs raised, palms to viewer
        for side in (-1, 1):
            sh = (cx + side * 128 * s, 606 + cy_off)
            el = (cx + side * 238 * s, 656 + cy_off)
            wr = (cx + side * 252 * s, 556 + cy_off)
            c.curve([sh, el, wr], 76 * s, INK)
            c.curve([sh, el, wr], 58 * s, GOLD)
            paw(c, wr[0], wr[1] - 34 * s, 56 * s, flip=side)
    elif pose == "blame":
        # left paw shrugs, right paw points accusingly at the torn cushion
        sh = (cx - 128 * s, 606 + cy_off)
        el = (cx - 238 * s, 656 + cy_off)
        wr = (cx - 252 * s, 556 + cy_off)
        c.curve([sh, el, wr], 76 * s, INK)
        c.curve([sh, el, wr], 58 * s, GOLD)
        paw(c, wr[0], wr[1] - 34 * s, 56 * s, flip=-1)
        sh2 = (cx + 128 * s, 620 + cy_off)
        el2 = (cx + 252 * s, 700 + cy_off)
        wr2 = (cx + 322 * s, 762 + cy_off)
        c.curve([sh2, el2, wr2], 76 * s, INK)
        c.curve([sh2, el2, wr2], 58 * s, GOLD)
        c.ellipse_o(wr2[0] + 18 * s, wr2[1] + 10 * s, 46 * s, 38 * s, CREAM, ow=5)
        c.line((wr2[0] + 34 * s, wr2[1] + 18 * s), (wr2[0] + 60 * s, wr2[1] + 44 * s), 38 * s, INK)
        c.line((wr2[0] + 34 * s, wr2[1] + 18 * s), (wr2[0] + 60 * s, wr2[1] + 44 * s), 26 * s, CREAM)
        c.ellipse(wr2[0] + 30 * s, wr2[1] + 2 * s, 13 * s, 10 * s, PINK)

    head(c, cx, 392 + cy_off, s,
         glance=1 if pose == "blame" else 0,
         smile=0.7 if pose == "blame" else 1.0)
    crown(c, cx, 392 + cy_off, s)
    c.puff(cx + 96 * s, 612 + cy_off, 30 * s)          # chest tuft
    c.puff(cx + 44 * s, 420 + cy_off, 17 * s, ow=3)    # fluff on the nose


def dog_lounging(c):
    """Variant C: sprawled on the crater like a throne, chin on paws."""
    cx = 512
    c.curve([(cx + 210, 830), (cx + 340, 836), (cx + 372, 756)], 56, INK)
    c.curve([(cx + 210, 830), (cx + 340, 836), (cx + 372, 756)], 40, GOLD)
    # horizontal body
    c.ellipse_o(cx, 742, 300, 138, GOLD, ow=6)
    c.ellipse(cx - 40, 700, 210, 84, GOLD_L)
    c.ellipse(cx + 30, 796, 220, 66, CREAM)
    # stretched front legs + crossed paws under chin
    for side in (-1, 1):
        c.curve([(cx + side * 120, 800), (cx + side * 150, 862),
                 (cx + side * 96, 892)], 66, INK)
        c.curve([(cx + side * 120, 800), (cx + side * 150, 862),
                 (cx + side * 96, 892)], 48, GOLD)
        c.ellipse_o(cx + side * 84, 896, 58, 34, CREAM, ow=5)
    # hind paw kicked out left
    c.ellipse_o(cx - 322, 856, 62, 38, CREAM, ow=5)
    head(c, cx, 560, 1.02, lids=1.0, smile=0.8)
    crown(c, cx, 560, 1.02)
    c.puff(cx + 48, 588, 17, ow=3)


def crater_rim(c):
    # torn rim + stuffing in FRONT of the haunches: dog sits IN the crater
    # small jagged fabric teeth at the crater sides, not flags on the dog
    for f in [((336, 884), (292, 934), (356, 918), (398, 946), (428, 902)),
              ((688, 884), (732, 932), (668, 916), (628, 944), (598, 902))]:
        c.poly_o(list(f), BURG_D, ow=4)
    for (x, y, r) in [(288, 818, 40), (736, 818, 42), (352, 902, 30),
                      (672, 902, 32), (512, 912, 28)]:
        c.puff(x, y, r)


def foreground(c):
    # flying puffs
    for (x, y, r) in [(132, 288, 32), (896, 252, 38), (884, 430, 26),
                      (128, 446, 24), (934, 616, 27), (92, 640, 25),
                      (712, 150, 24), (308, 138, 27)]:
        c.puff(x, y, r)
    # foreground drifts
    for (x, y, r) in [(104, 978, 60), (232, 998, 46), (920, 978, 62),
                      (796, 1000, 44), (512, 1014, 48)]:
        c.puff(x, y, r)
    # paw-print trail in the drift toward the sofa
    for (x, y) in [(452, 972), (486, 932), (540, 972), (574, 932)]:
        c.ellipse(x, y, 15, 11, (196, 146, 58))
        for dx in (-12, 0, 12):
            c.ellipse(x + dx, y - 14, 5, 7, (196, 146, 58))


def render(variant):
    c = Canvas()
    background(c)
    if variant == "D":
        sofa(c, top=520)
        explosion(c, 512, 440, 452, 358, spikes=16)
        crater(c, cy=826, rx=300, ry=96)
        dog_sitting(c, pose="shrug", s=1.22, cy_off=-66)
        crater_rim(c)
    elif variant == "C":
        sofa(c)
        explosion(c, 512, 494, 388, 318)
        crater(c, cy=792, rx=310, ry=112)
        dog_lounging(c)
        crater_rim(c)
    elif variant == "B":
        sofa(c)
        explosion(c, 512, 494, 388, 318)
        crater(c)
        dog_sitting(c, pose="blame")
        crater_rim(c)
    else:  # A
        sofa(c)
        explosion(c, 512, 494, 388, 318)
        crater(c)
        dog_sitting(c, pose="shrug")
        crater_rim(c)
    foreground(c)
    return c.downsample()


DEFAULT_VARIANT = "A"


def main(argv):
    out = argv[1] if len(argv) > 1 else "/output/entry.png"
    variant = (argv[2] if len(argv) > 2 else DEFAULT_VARIANT).upper()
    if variant not in "ABCD":
        variant = DEFAULT_VARIANT
    write_png(out, render(variant))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
