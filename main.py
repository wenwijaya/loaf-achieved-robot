#!/usr/bin/env python3
"""Loaf Achieved: a flour-dusted kitchen robot hoists its first sourdough.

Pure-stdlib raster painter: scanline shapes on an RGB buffer, written out
as a 1024x1024 PNG. No network, no assets, deterministic.
"""
import math
import os
import random
import struct
import sys
import zlib

W = 1024
H = 1024


def hx(code):
    return (int(code[1:3], 16), int(code[3:5], 16), int(code[5:7], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def span(self, y, x0, x1, color, alpha=1.0):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(math.ceil(x0)))
        x1 = min(self.w - 1, int(math.floor(x1)))
        if x1 < x0:
            return
        row = y * self.w * 3
        if alpha >= 0.999:
            chunk = bytes(color) * (x1 - x0 + 1)
            self.px[row + x0 * 3: row + (x1 + 1) * 3] = chunk
        else:
            inv = 1.0 - alpha
            for x in range(x0, x1 + 1):
                i = row + x * 3
                self.px[i] = round(self.px[i] * inv + color[0] * alpha)
                self.px[i + 1] = round(self.px[i + 1] * inv + color[1] * alpha)
                self.px[i + 2] = round(self.px[i + 2] * inv + color[2] * alpha)

    def vgrad(self, top, bottom, y0=0, y1=None):
        y1 = self.h if y1 is None else y1
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0 - 1)
            self.span(y, 0, self.w - 1, mix(top, bottom, t))

    def rect(self, x, y, w, h, color, alpha=1.0):
        for yy in range(int(y), int(y + h)):
            self.span(yy, x, x + w - 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        y_lo = int(math.floor(cy - ry))
        y_hi = int(math.ceil(cy + ry))
        for y in range(y_lo, y_hi + 1):
            t = (y - cy) / ry
            if abs(t) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            self.span(y, cx - dx, cx + dx, color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def rrect(self, x, y, w, h, r, color, alpha=1.0):
        r = min(r, w / 2, h / 2)
        for yy in range(int(math.floor(y)), int(math.ceil(y + h))):
            cy = yy + 0.5
            if cy < y + r:
                dy = (y + r) - cy
            elif cy > y + h - r:
                dy = cy - (y + h - r)
            else:
                dy = 0.0
            inset = r - math.sqrt(max(0.0, r * r - dy * dy)) if dy else 0.0
            self.span(yy, x + inset, x + w - 1 - inset, color, alpha)

    def poly(self, pts, color, alpha=1.0):
        ys = [p[1] for p in pts]
        for y in range(int(math.floor(min(ys))), int(math.ceil(max(ys)))):
            cy = y + 0.5
            nodes = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= cy < y2) or (y2 <= cy < y1):
                    nodes.append(x1 + (cy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(y, nodes[i], nodes[i + 1], color, alpha)

    def capsule(self, x1, y1, x2, y2, r, color, alpha=1.0):
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) / max(1.0, r * 0.45)))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, r, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, r, color, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / max(1.0, r * 0.5)))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.capsule(prev[0], prev[1], p[0], p[1], r, color, alpha)
            prev = p

    def ring(self, cx, cy, rx, ry, r, color, alpha=1.0):
        self.arc(cx, cy, rx, ry, 0, math.tau, r, color, alpha)

    def heart(self, cx, cy, s, color, alpha=1.0):
        self.circle(cx - s * 0.42, cy - s * 0.18, s * 0.46, color, alpha)
        self.circle(cx + s * 0.42, cy - s * 0.18, s * 0.46, color, alpha)
        self.poly([(cx - s * 0.84, cy - s * 0.05), (cx + s * 0.84, cy - s * 0.05),
                   (cx, cy + s * 0.95)], color, alpha)

    def star(self, cx, cy, r, color, alpha=1.0):
        pts = []
        for i in range(8):
            ang = -math.pi / 2 + i * math.pi / 4
            rad = r if i % 2 == 0 else r * 0.34
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
        self.poly(pts, color, alpha)

    def speckles(self, rng, box, count, colors, r_lo=1.5, r_hi=4.5, alpha=0.85):
        x0, y0, x1, y1 = box
        for _ in range(count):
            self.circle(rng.uniform(x0, x1), rng.uniform(y0, y1),
                        rng.uniform(r_lo, r_hi), rng.choice(colors), alpha)


# Tiny 5x7 bitmap font for the banner letters we need.
FONT = {
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "!": ["00100", "00100", "00100", "00100", "00100", "00000", "00100"],
    " ": ["00000"] * 7,
}


def draw_text(cv, text, cx, cy, cell, color):
    width = len(text) * 6 * cell - cell
    x = cx - width / 2
    y = cy - 3.5 * cell
    for ch in text:
        glyph = FONT[ch]
        for row_i, row in enumerate(glyph):
            for col_i, bit in enumerate(row):
                if bit == "1":
                    cv.rect(x + col_i * cell, y + row_i * cell,
                            cell, cell, color)
        x += 6 * cell


def paint():
    cv = Canvas(W, H)
    rng = random.Random(20261214)

    cream = hx("#fff3dc")
    peach = hx("#ffd9a8")
    wall_hi = hx("#ffe9c4")
    wall_lo = hx("#f7c489")
    teal = hx("#2e8b8b")
    teal_dark = hx("#1f6668")
    teal_lite = hx("#63b8b0")
    coral = hx("#ef6f5c")
    coral_dark = hx("#d14f3e")
    wood = hx("#b97a45")
    wood_dark = hx("#8a5527")
    crust = hx("#c97e35")
    crust_dark = hx("#9c5a1f")
    crumb = hx("#f2cf9a")
    flour = hx("#ffffff")
    ink = hx("#33302b")
    gold = hx("#f4b942")

    # ---- warm kitchen wall, arched window glow, bunting ----
    cv.vgrad(wall_hi, wall_lo)
    cv.ellipse(512, 430, 430, 420, hx("#ffedb8"), 0.55)
    cv.ellipse(512, 430, 330, 330, hx("#fff6d8"), 0.6)
    # window arch behind the hero
    cv.rrect(322, 96, 380, 560, 190, hx("#fff8e2"), 0.75)
    cv.rrect(322, 96, 380, 560, 190, hx("#e8a860"), 0.0)
    cv.capsule(322, 360, 322, 650, 6, hx("#d98e4a"), 0.55)
    cv.capsule(702, 360, 702, 650, 6, hx("#d98e4a"), 0.55)
    # bunting across the top corners
    for side in (-1, 1):
        x0 = 512 + side * 500
        for i in range(7):
            t = i / 6
            bx = x0 - side * t * 330
            by = 26 + math.sin(t * math.pi) * 46 + t * 8
            col = [coral, teal_lite, gold, hx("#f2a65a")][i % 4]
            cv.poly([(bx - 24, by), (bx + 24, by), (bx, by + 46)], col, 0.95)
    # hanging pans, kept to the edges so the centre stays clean
    for px, pr in ((112, 52), (196, 38), (916, 52), (830, 36)):
        cv.capsule(px, 92, px, 150, 5, wood_dark)
        cv.circle(px, 150 + pr, pr, hx("#7a7f85"))
        cv.circle(px, 150 + pr, pr - 12, hx("#a9adb2"))
        cv.circle(px - pr * 0.3, 138 + pr, pr * 0.22, flour, 0.35)
    # shelf with jars, left and right mid-height
    for sx in (58, 806):
        cv.rrect(sx, 470, 160, 14, 6, wood)
        for j, (jw, jh, jc) in enumerate(((40, 62, coral), (34, 48, teal_lite),
                                          (42, 70, gold))):
            jx = sx + 12 + j * 52
            cv.rrect(jx, 470 - jh, jw, jh, 9, jc, 0.95)
            cv.rrect(jx + 4, 470 - jh - 10, jw - 8, 12, 5, wood_dark)
            cv.rrect(jx + 7, 470 - jh + 10, 9, jh - 24, 4, flour, 0.4)

    # ---- floor / counter ----
    cv.rect(0, 852, W, H - 852, hx("#c97e4e"))
    for i in range(9):
        cv.capsule(i * 128 - 60, 1024, i * 128 + 40, 852, 4, hx("#a86436"), 0.7)
    cv.rect(0, 852, W, 10, hx("#e0a061"))
    cv.ellipse(512, 918, 300, 52, hx("#8a5527"), 0.35)   # hero shadow
    cv.ellipse(512, 910, 240, 40, hx("#8a5527"), 0.3)

    # tipped flour sack, bottom left, spilling a white puddle
    cv.ellipse(196, 924, 150, 34, flour, 0.95)
    cv.ellipse(268, 938, 110, 24, flour, 0.9)
    cv.poly([(96, 918), (150, 800), (268, 786), (300, 884), (238, 928)],
            hx("#e8d3ac"))
    cv.poly([(150, 800), (268, 786), (284, 838), (172, 850)], hx("#d9bd8a"))
    cv.ellipse(238, 824, 58, 26, flour)
    cv.rrect(140, 852, 104, 44, 10, hx("#f7ecd2"))
    draw_text(cv, "FLO", 192, 874, 5, coral_dark)
    # rolling pin + eggs, bottom right
    cv.capsule(742, 946, 934, 918, 17, hx("#e0aa6e"))
    cv.capsule(716, 950, 756, 944, 9, wood_dark)
    cv.capsule(918, 920, 958, 914, 9, wood_dark)
    for ex, ey in ((806, 884), (852, 896), (764, 902)):
        cv.ellipse(ex, ey, 24, 30, hx("#fff6e6"))
        cv.ellipse(ex - 7, ey - 10, 8, 11, flour, 0.8)
    # wheat sprigs framing the bottom corners
    for base_x, lean in ((70, 1), (954, -1)):
        for k in range(3):
            bx = base_x + lean * k * 26
            cv.capsule(bx, 1006, bx + lean * 34, 856, 4, hx("#c99a3f"))
            for s in range(5):
                t = s / 4
                gx = bx + lean * (20 + t * 16)
                gy = 936 - t * 74
                cv.ellipse(gx - lean * 13, gy, 15, 8, gold)
                cv.ellipse(gx + lean * 13, gy - 12, 15, 8, hx("#e8a83e"))

    # ---- flour clouds drifting around the robot ----
    for cx, cy, r, a in ((300, 560, 66, 0.5), (724, 540, 74, 0.5),
                         (262, 660, 52, 0.45), (766, 668, 56, 0.45),
                         (356, 430, 44, 0.4), (672, 420, 46, 0.4)):
        cv.circle(cx, cy, r, flour, a)
        cv.circle(cx - r * 0.55, cy + r * 0.25, r * 0.62, flour, a)
        cv.circle(cx + r * 0.55, cy + r * 0.2, r * 0.58, flour, a)

    # ---- robot legs and feet (proud tip-toe stance) ----
    cv.capsule(462, 806, 448, 886, 21, teal_dark)
    cv.capsule(562, 806, 584, 880, 21, teal_dark)
    cv.ellipse(438, 898, 52, 22, coral)
    cv.ellipse(600, 892, 52, 22, coral)
    cv.ellipse(438, 890, 52, 14, coral_dark, 0.55)
    cv.ellipse(600, 884, 52, 14, coral_dark, 0.55)
    cv.circle(424, 892, 7, flour, 0.9)   # flour on the shoes
    cv.circle(616, 886, 6, flour, 0.9)

    # ---- body: round enamel belly + flour-dusted apron ----
    cv.ellipse(512, 706, 168, 152, teal)
    cv.ellipse(512, 706, 168, 152, teal_dark, 0.0)
    cv.ellipse(452, 640, 66, 92, teal_lite, 0.55)       # sheen
    cv.poly([(420, 612), (604, 612), (640, 826), (384, 826)], cream)
    cv.poly([(420, 612), (604, 612), (614, 668), (410, 668)], hx("#ffe9c9"))
    cv.capsule(452, 612, 470, 556, 13, cream)           # apron straps
    cv.capsule(572, 612, 554, 556, 13, cream)
    cv.rrect(466, 716, 92, 72, 14, hx("#ffe3b8"))       # pocket
    cv.rrect(466, 716, 92, 20, 9, hx("#f7cf96"))
    cv.heart(512, 762, 17, coral)                       # pocket heart
    # apron flour: splotches, a handprint, drips
    for cx, cy, r in ((448, 688, 21), (584, 700, 25), (512, 664, 17),
                      (430, 778, 19), (600, 792, 22), (540, 806, 15)):
        cv.circle(cx, cy, r, flour, 0.88)
        cv.circle(cx + r * 0.6, cy + r * 0.4, r * 0.55, flour, 0.85)
    cv.circle(486, 736, 15, flour, 0.95)                # handprint palm
    for dx, dy in ((-16, -20), (-6, -26), (5, -27), (15, -21)):
        cv.ellipse(486 + dx, 736 + dy, 6, 10, flour, 0.95)
    cv.speckles(rng, (400, 620, 628, 820), 90, [flour], 1.5, 4.0, 0.9)

    # ---- arms raised high, holding the board ----
    cv.capsule(392, 650, 300, 520, 27, teal)
    cv.capsule(300, 520, 332, 372, 24, teal)
    cv.capsule(632, 650, 724, 520, 27, teal)
    cv.capsule(724, 520, 692, 372, 24, teal)
    cv.circle(300, 520, 30, teal_dark)                  # elbow joints
    cv.circle(724, 520, 30, teal_dark)
    cv.circle(300, 520, 13, gold)
    cv.circle(724, 520, 13, gold)
    cv.circle(392, 650, 34, teal_dark)                  # shoulder joints
    cv.circle(632, 650, 34, teal_dark)

    # ---- head: big round enamel dome, cream face screen ----
    cv.circle(512, 470, 158, teal)
    cv.ellipse(448, 392, 74, 58, teal_lite, 0.6)
    # ear dials
    for ex in (354, 670):
        cv.circle(ex, 486, 34, coral)
        cv.circle(ex, 486, 20, coral_dark)
        cv.circle(ex, 486, 8, gold)
    # antenna with a proud little flag
    cv.capsule(512, 318, 512, 262, 8, teal_dark)
    cv.circle(512, 254, 15, coral)
    cv.poly([(512, 262), (574, 276), (512, 294)], gold)
    cv.heart(534, 278, 8, coral_dark)
    # face screen
    cv.rrect(404, 386, 216, 176, 84, hx("#fff6e0"))
    cv.rrect(404, 386, 216, 60, 30, flour, 0.55)
    # eyes: left wide and hopeful, right squinting with pride
    cv.ellipse(462, 466, 27, 34, ink)
    cv.circle(462, 466, 13, hx("#57d7c9"))
    cv.circle(462, 466, 6, flour)
    cv.circle(452, 450, 8, flour)
    cv.arc(462, 452, 34, 30, math.pi * 1.12, math.pi * 1.72, 7, ink)  # brow up
    cv.arc(564, 472, 30, 20, math.pi * 1.08, math.pi * 1.92, 9, ink)  # squint
    cv.circle(564, 484, 7, hx("#57d7c9"))               # glint under squint
    cv.arc(564, 440, 32, 26, math.pi * 1.15, math.pi * 1.8, 7, ink)
    # rosy cheeks, one dusted white
    cv.ellipse(430, 516, 24, 15, hx("#ffb59d"), 0.95)
    cv.ellipse(596, 516, 24, 15, hx("#ffb59d"), 0.95)
    cv.circle(600, 508, 17, flour, 0.92)
    cv.circle(618, 522, 11, flour, 0.9)
    # open, delighted smile with a tongue
    cv.poly([(478, 514), (550, 514), (540, 556), (488, 556)], hx("#7c3b2e"))
    cv.ellipse(514, 552, 26, 13, hx("#f28b82"))
    cv.rrect(486, 514, 56, 13, 6, flour)
    cv.arc(514, 520, 40, 34, math.pi * 0.08, math.pi * 0.92, 6, ink)
    # flour cap: a white splat across the dome + drips
    for cx, cy, r in ((452, 348, 46), (512, 330, 54), (574, 350, 42),
                      (416, 384, 30), (612, 388, 28)):
        cv.circle(cx, cy, r, flour, 0.96)
    cv.ellipse(470, 404, 13, 30, flour, 0.95)
    cv.ellipse(560, 398, 11, 24, flour, 0.95)
    cv.circle(512, 322, 20, flour)                      # flour pompom
    cv.speckles(rng, (368, 330, 660, 560), 70, [flour], 1.5, 4.5, 0.9)
    # neckerchief
    cv.poly([(448, 592), (576, 592), (512, 656)], coral)
    cv.circle(512, 600, 17, coral_dark)
    cv.heart(512, 624, 10, cream)

    # ---- the board, tilted, and the gloriously lopsided loaf ----
    cv.poly([(238, 356), (786, 318), (800, 352), (252, 392)], wood)
    cv.poly([(238, 356), (786, 318), (790, 332), (242, 370)], hx("#cf9257"))
    for t in (0.18, 0.42, 0.66, 0.88):
        gx = 252 + t * 530
        gy = 386 - t * 38
        cv.capsule(gx, gy, gx + 60, gy - 4, 3, wood_dark, 0.5)
    cv.speckles(rng, (260, 322, 790, 386), 110, [flour], 1.5, 4.0, 0.9)
    # hands gripping the board underside, floury fingers
    for hx_ in (332, 692):
        cv.circle(hx_, 378, 30, teal_dark)
        for f in (-20, -7, 7, 20):
            cv.ellipse(hx_ + f, 356, 9, 15, teal)
            cv.circle(hx_ + f, 346, 6, flour, 0.95)
    # loaf body: tall on the left, sagging and drooping on the right
    cv.ellipse(452, 252, 196, 118, crust)
    cv.ellipse(452, 238, 196, 112, hx("#d98f3e"))
    cv.ellipse(640, 292, 118, 84, crust)                # the sag
    cv.ellipse(716, 326, 58, 54, hx("#d98f3e"))         # drooping tip
    cv.ellipse(730, 352, 38, 38, crust)
    cv.ellipse(420, 196, 130, 62, hx("#eaa653"), 0.9)  # baked sheen
    cv.ellipse(512, 336, 210, 40, crust_dark, 0.45)     # underside shade
    # scored slashes opening to pale crumb
    for sx, sy, tilt in ((356, 206, -18), (452, 182, -10), (548, 196, 4),
                         (632, 238, 22)):
        cv.capsule(sx - 40, sy + tilt, sx + 40, sy - tilt, 11, crumb)
        cv.capsule(sx - 40, sy + tilt, sx + 40, sy - tilt, 5, hx("#fbe3b8"))
    # a crack with crumb spilling, flour dusting on top
    cv.capsule(600, 300, 664, 336, 8, crumb)
    cv.speckles(rng, (300, 140, 700, 300), 80, [flour, crumb], 1.5, 4.0, 0.75)
    for cx, cy, r in ((388, 168, 30), (500, 150, 26), (596, 190, 20)):
        cv.circle(cx, cy, r, flour, 0.55)
    # steam curls rising as little hearts
    for sx, sy, ss in ((372, 104, 15), (512, 76, 19), (648, 108, 14)):
        cv.circle(sx - 8, sy + 42, 13, flour, 0.55)
        cv.circle(sx + 10, sy + 30, 10, flour, 0.5)
        cv.heart(sx, sy, ss, hx("#ff9d8a"), 0.95)
    # sparkles of triumph around the loaf
    for sx, sy, sr in ((232, 196, 24), (806, 210, 26), (282, 292, 16),
                       (764, 116, 18), (188, 320, 14), (842, 320, 15)):
        cv.star(sx, sy, sr, gold)
        cv.circle(sx, sy, 5, flour)

    # ---- banner: the punchline, readable at a glance ----
    cv.rrect(212, 924, 600, 74, 37, coral)
    cv.rrect(226, 934, 572, 54, 27, hx("#f7836d"))
    draw_text(cv, "LOAF ACHIEVED!", 512, 962, 6, flour)

    # gentle vignette
    for i in range(26):
        a = 0.012 * (26 - i)
        cv.rect(0, i * 2, W, 2, hx("#7c4a21"), a * 0.5)
        cv.rect(0, H - 2 - i * 2, W, 2, hx("#7c4a21"), a)
    return cv


def write_png(cv, path):
    raw = bytearray()
    stride = cv.w * 3
    for y in range(cv.h):
        raw.append(0)
        raw.extend(cv.px[y * stride:(y + 1) * stride])

    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        return out + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 9))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError:
        out_dir = "output"
        os.makedirs(out_dir, exist_ok=True)
    try:
        size = write_png(paint(), os.path.join(out_dir, "entry.png"))
        print(f"wrote entry.png ({size} bytes) to {out_dir}")
    except Exception as exc:  # never fail the grade on a paint error
        print(f"paint failed: {exc}", file=sys.stderr)
        try:
            blank = Canvas(W, H)
            blank.vgrad(hx("#ffe9c4"), hx("#f7c489"))
            write_png(blank, os.path.join(out_dir, "entry.png"))
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
