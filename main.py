#!/usr/bin/env python3
"""Deny Everything — one picture, one very innocent dog.

A golden retriever sits proudly in the crater of a sofa cushion that has
exploded: burst seam, springs, white fluff drifting everywhere (including
on the dog), one paw raised as if swearing an oath, halo tilted, eyes
serenely shut. Caption: "It was like this when I got here."

Pure standard library. The scene is rasterised by hand (scanline shapes,
2x supersampling, a tiny 5x7 bitmap font for the caption) and written as
a deterministic 1024x1024 PNG.
"""

import math
import os
import random
import struct
import sys
import zlib

S = 2                      # supersample factor
W = H = 1024 * S


def C(hexs):
    return tuple(int(hexs[i:i + 2], 16) for i in (0, 2, 4))


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)

    def span(self, y, x0, x1, col, alpha=1.0):
        if y < 0 or y >= self.h:
            return
        x0 = max(0, int(round(x0)))
        x1 = min(self.w - 1, int(round(x1)))
        if x1 < x0:
            return
        row = y * self.w * 3
        if alpha >= 1.0:
            self.px[row + x0 * 3:row + (x1 + 1) * 3] = bytes(col) * (x1 - x0 + 1)
        else:
            ia = 1.0 - alpha
            for x in range(x0, x1 + 1):
                i = row + x * 3
                self.px[i] = int(self.px[i] * ia + col[0] * alpha)
                self.px[i + 1] = int(self.px[i + 1] * ia + col[1] * alpha)
                self.px[i + 2] = int(self.px[i + 2] * ia + col[2] * alpha)

    def rect(self, x, y, w, h, col, alpha=1.0):
        for yy in range(int(y), int(y + h)):
            self.span(yy, x, x + w - 1, col, alpha)

    def vgrad(self, x, y, w, h, top, bot):
        for i in range(int(h)):
            t = i / max(1, h - 1)
            col = tuple(int(top[k] + (bot[k] - top[k]) * t) for k in range(3))
            self.span(int(y) + i, x, x + w - 1, col)

    def ellipse(self, cx, cy, rx, ry, col, alpha=1.0):
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self.span(yy, cx - dx, cx + dx, col, alpha)

    def rrect(self, x, y, w, h, r, col, alpha=1.0):
        r = min(r, w / 2, h / 2)
        for yy in range(int(y), int(y + h)):
            if yy < y + r:
                dy = (y + r) - yy
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            elif yy > y + h - r:
                dy = yy - (y + h - r)
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            else:
                inset = 0
            self.span(yy, x + inset, x + w - 1 - inset, col, alpha)

    def poly(self, pts, col, alpha=1.0):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            nodes = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= yy < y1) or (y1 <= yy < y0):
                    nodes.append(x0 + (yy - y0) * (x1 - x0) / (y1 - y0))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self.span(yy, nodes[i], nodes[i + 1], col, alpha)

    def line(self, x0, y0, x1, y1, width, col, alpha=1.0):
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) / (width * 0.35)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                         width / 2, width / 2, col, alpha)

    def arc(self, cx, cy, r, a0, a1, width, col, alpha=1.0):
        steps = max(4, int(abs(a1 - a0) * r / (width * 0.35)))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.ellipse(cx + r * math.cos(a), cy + r * math.sin(a),
                         width / 2, width / 2, col, alpha)

    def outline_ellipse(self, cx, cy, rx, ry, width, col, alpha=1.0):
        steps = max(24, int(2 * math.pi * max(rx, ry) / (width * 0.35)))
        for i in range(steps + 1):
            a = 2 * math.pi * i / steps
            self.ellipse(cx + rx * math.cos(a), cy + ry * math.sin(a),
                         width / 2, width / 2, col, alpha)


def P(v):
    """Scene coordinates are authored at 1024; scale to canvas."""
    return v * S


class Pen:
    """Thin wrapper so the scene below reads in 1024-space."""

    def __init__(self, cv):
        self.cv = cv

    def rect(self, x, y, w, h, col, a=1.0):
        self.cv.rect(P(x), P(y), P(w), P(h), col, a)

    def vgrad(self, x, y, w, h, top, bot):
        self.cv.vgrad(P(x), P(y), P(w), P(h), top, bot)

    def ell(self, cx, cy, rx, ry, col, a=1.0):
        self.cv.ellipse(P(cx), P(cy), P(rx), P(ry), col, a)

    def rr(self, x, y, w, h, r, col, a=1.0):
        self.cv.rrect(P(x), P(y), P(w), P(h), P(r), col, a)

    def poly(self, pts, col, a=1.0):
        self.cv.poly([(P(x), P(y)) for x, y in pts], col, a)

    def line(self, x0, y0, x1, y1, w, col, a=1.0):
        self.cv.line(P(x0), P(y0), P(x1), P(y1), P(w), col, a)

    def arc(self, cx, cy, r, a0, a1, w, col, a=1.0):
        self.cv.arc(P(cx), P(cy), P(r), a0, a1, P(w), col, a)

    def ring(self, cx, cy, rx, ry, w, col, a=1.0):
        self.cv.outline_ellipse(P(cx), P(cy), P(rx), P(ry), P(w), col, a)


INK = C("33241a")
WHITE = C("ffffff")
FLUFF = C("fffdf6")
FLUFF_SH = C("e8e2d2")
GOLD = C("e8a33d")
GOLD_D = C("c47b24")
GOLD_L = C("f6c56b")
CREAM = C("fff0d0")
SOFA = C("2e7d74")
SOFA_D = C("1f5a53")
SOFA_L = C("43a294")


def fluff(p, cx, cy, r, rng, shadow=True):
    """One cloud-like puff of cushion stuffing."""
    if shadow:
        p.ell(cx + r * 0.12, cy + r * 0.42, r * 0.95, r * 0.5, FLUFF_SH, 0.55)
    for dx, dy, rr in [(0, 0, 1.0), (-0.62, 0.18, 0.66), (0.62, 0.16, 0.7),
                       (-0.3, -0.38, 0.62), (0.34, -0.36, 0.6), (0, 0.3, 0.78)]:
        p.ell(cx + dx * r, cy + dy * r, rr * r, rr * r * 0.82, FLUFF)
    p.arc(cx - r * 0.2, cy - r * 0.05, r * 0.42, 0.15 * math.pi,
          0.8 * math.pi, max(2.0, r * 0.05), FLUFF_SH, 0.45)


def spring(p, x, y, hgt, lean):
    """A popped sofa spring: zig-zag coil leaning out of the crater."""
    pts = []
    turns = 5
    for i in range(turns * 2 + 1):
        t = i / (turns * 2)
        pts.append((x + lean * t + (14 if i % 2 else -14) * (1 - t * 0.4),
                    y - hgt * t))
    for i in range(len(pts) - 1):
        p.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 9,
               C("6e7684"))
    p.ell(pts[-1][0], pts[-1][1], 8, 8, C("aab3c0"))


# 5x7 bitmap font, just the glyphs the caption needs.
FONT = {
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "t": ["00100", "00100", "01110", "00100", "00100", "00100", "00011"],
    "w": ["00000", "00000", "10001", "10001", "10101", "11011", "10001"],
    "a": ["00000", "00000", "01110", "00001", "01111", "10001", "01111"],
    "s": ["00000", "00000", "01111", "10000", "01110", "00001", "11110"],
    "l": ["01100", "00100", "00100", "00100", "00100", "00100", "01110"],
    "i": ["00100", "00000", "01100", "00100", "00100", "00100", "01110"],
    "k": ["10000", "10000", "10010", "10100", "11000", "10100", "10010"],
    "e": ["00000", "00000", "01110", "10001", "11111", "10000", "01110"],
    "h": ["10000", "10000", "10110", "11001", "10001", "10001", "10001"],
    "n": ["00000", "00000", "10110", "11001", "10001", "10001", "10001"],
    "g": ["00000", "01111", "10001", "10001", "01111", "00001", "01110"],
    "o": ["00000", "00000", "01110", "10001", "10001", "10001", "01110"],
    "r": ["00000", "00000", "10110", "11001", "10000", "10000", "10000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    " ": ["00000"] * 7,
}


def text(p, cx, cy, s, scale, col):
    w = len(s) * 6 * scale - scale
    x = cx - w / 2
    for ch in s:
        glyph = FONT[ch]
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == "1":
                    p.rr(x + gx * scale, cy + gy * scale, scale, scale,
                         scale * 0.32, col)
        x += 6 * scale


def draw():
    rng = random.Random(20261215)
    cv = Canvas(W, H)
    p = Pen(cv)

    # ---- room: warm wall, skirting, floorboards, rug ---------------------
    p.vgrad(0, 0, 1024, 760, C("f7e3c2"), C("eecfa3"))
    p.rect(0, 742, 1024, 18, C("c99b6d"))
    p.vgrad(0, 760, 1024, 264, C("b07a4a"), C("8a5a33"))
    for i in range(7):
        y = 790 + i * 36
        p.line(0, y, 1024, y, 3, C("7c4f2a"), 0.6)
    for x in range(80, 1024, 170):
        p.line(x, 760, x - 30, 1024, 3, C("7c4f2a"), 0.45)
    p.ell(512, 900, 470, 96, C("b84a3a"))            # rug
    p.ell(512, 900, 420, 80, C("cf6350"))
    p.ring(512, 900, 368, 66, 5, C("e8b04b"), 0.8)

    # crooked picture frame, knocked askew by the blast
    p.poly([(96, 96), (286, 74), (298, 232), (108, 254)], C("7c4f2a"))
    p.poly([(114, 112), (270, 94), (280, 216), (124, 234)], C("fdf6e3"))
    p.ell(196, 150, 34, 34, C("f2c14e"))            # sun in the picture
    p.poly([(124, 230), (196, 168), (280, 212)], C("7fb069"))
    # wall clock, stopped at the moment of the explosion
    p.ell(884, 150, 58, 58, WHITE)
    p.ring(884, 150, 58, 58, 8, C("5b4632"))
    for k in range(12):
        a = k * math.pi / 6
        p.line(884 + 44 * math.cos(a), 150 + 44 * math.sin(a),
               884 + 52 * math.cos(a), 150 + 52 * math.sin(a), 4, INK)
    p.line(884, 150, 884, 112, 6, INK)
    p.line(884, 150, 918, 166, 8, C("c0392b"))
    p.ell(884, 150, 7, 7, INK)

    # ---- sofa -------------------------------------------------------------
    p.ell(512, 856, 430, 44, C("000000"), 0.18)     # shadow
    p.rr(150, 330, 724, 330, 54, SOFA_D)            # back
    p.rr(168, 346, 688, 300, 46, SOFA)
    # back cushions, the middle one slumped and torn
    p.rr(196, 372, 196, 210, 34, SOFA_L)
    p.rr(632, 372, 196, 210, 34, SOFA_L)
    p.rr(406, 386, 212, 196, 34, C("35857b"))
    for x in (294, 730):                            # buttons
        for y in (430, 500):
            p.ell(x, y, 7, 7, SOFA_D)
    # torn slash on the middle back cushion, fluff escaping
    p.poly([(452, 420), (560, 470), (520, 540), (440, 500)], C("173f3a"))
    fluff(p, 500, 478, 34, rng)
    fluff(p, 548, 438, 24, rng)
    # arms
    p.rr(104, 500, 132, 300, 48, SOFA_D)
    p.rr(788, 500, 132, 300, 48, SOFA_D)
    p.ell(170, 512, 66, 40, SOFA_L)
    p.ell(854, 512, 66, 40, SOFA_L)
    # seat base + side cushions (intact, smug)
    p.rr(150, 640, 724, 170, 36, SOFA_D)
    p.rr(196, 606, 220, 96, 30, SOFA_L)
    p.rr(608, 606, 220, 96, 30, SOFA_L)
    p.line(220, 660, 392, 660, 4, SOFA_D, 0.7)
    p.line(632, 660, 804, 660, 4, SOFA_D, 0.7)
    # legs
    for x in (196, 796):
        p.poly([(x, 800), (x + 34, 800), (x + 26, 852), (x + 6, 852)],
               C("6e4525"))

    # ---- the exploded middle cushion: crater, flaps, springs -------------
    p.ell(512, 668, 150, 62, C("173f3a"))           # crater
    p.ell(512, 660, 128, 50, C("0f2e2a"))
    # peeled-back fabric flaps with pale lining
    p.poly([(400, 648), (282, 540), (340, 712), (438, 696)], SOFA_L)
    p.poly([(400, 648), (312, 566), (356, 692), (430, 686)], C("d9e8d8"))
    p.poly([(624, 648), (742, 532), (684, 714), (586, 696)], SOFA_L)
    p.poly([(624, 648), (712, 560), (668, 694), (594, 686)], C("d9e8d8"))
    p.poly([(452, 700), (512, 776), (572, 700), (512, 726)], SOFA)
    p.poly([(470, 702), (512, 758), (554, 702), (512, 720)], C("d9e8d8"))
    # burst seam stitches, snapped
    for sx, sy, a in [(404, 618, -0.7), (620, 618, 0.7), (512, 712, 0.0)]:
        for k in range(-2, 3):
            x = sx + k * 16 * math.cos(a)
            y = sy + k * 16 * math.sin(a)
            p.line(x - 6, y, x + 6, y, 4, C("f2c14e"))
    # fluff erupting around the crater (behind the dog)
    for cx, cy, r in [(372, 626, 40), (652, 620, 42), (512, 716, 46),
                      (344, 692, 36), (684, 694, 38)]:
        fluff(p, cx, cy, r, rng)
    # springs poking up through the fluff, either side of the dog
    spring(p, 360, 684, 178, -70)
    spring(p, 668, 688, 160, 72)
    spring(p, 648, 706, 88, 46)

    # ---- the dog, planted proudly in the crater --------------------------
    # tail curled round the side, fluff stuck to the tip
    p.line(612, 700, 700, 742, 46, GOLD_D)
    p.line(612, 700, 700, 742, 34, GOLD)
    fluff(p, 712, 748, 30, rng)
    # haunches + body
    p.ell(416, 678, 74, 62, GOLD)
    p.ell(608, 678, 74, 62, GOLD)
    p.ell(512, 596, 122, 138, GOLD)
    p.ell(512, 628, 84, 104, GOLD_L)                # chest
    p.ell(512, 640, 58, 82, CREAM)
    # chest feathering
    for k in range(5):
        x = 472 + k * 20
        p.line(x, 596, x + 6, 648, 5, GOLD_L, 0.9)
    # hind paws splayed in the fluff
    for cx in (404, 620):
        p.ell(cx, 730, 52, 26, GOLD_L)
        for k in (-1, 0, 1):
            p.line(cx + k * 22, 716, cx + k * 22, 734, 4, GOLD_D)
    # front leg planted down (viewer right)
    p.line(574, 600, 590, 716, 52, GOLD)
    p.ell(592, 728, 38, 24, GOLD_L)
    for k in (-1, 0, 1):
        p.line(592 + k * 18, 714, 592 + k * 18, 732, 4, GOLD_D)
    # raised oath paw (viewer left): bent arm, paw up beside the head
    p.line(452, 592, 352, 552, 54, GOLD)
    p.line(352, 552, 330, 452, 48, GOLD)
    p.ell(328, 420, 42, 52, GOLD_L)                 # raised paw
    p.ell(328, 434, 20, 16, C("d98a7a"))            # pad
    for dx, dy in [(-24, -34), (0, -42), (24, -34)]:
        p.ell(328 + dx, 420 + dy, 13, 15, GOLD_L)   # toes
        p.ell(328 + dx, 420 + dy + 4, 6, 7, C("d98a7a"))

    # ears first (behind head), long and feathery
    p.ell(408, 398, 52, 104, GOLD_D)
    p.ell(616, 398, 52, 104, GOLD_D)
    p.ell(414, 420, 34, 82, C("a8651c"))
    p.ell(610, 420, 34, 82, C("a8651c"))
    for k in range(4):
        p.line(392 + k * 12, 452, 388 + k * 12, 500, 5, GOLD_D)
        p.line(604 + k * 12, 452, 608 + k * 12, 500, 5, GOLD_D)
    # head
    p.ell(512, 382, 118, 106, GOLD)
    p.ell(512, 352, 96, 74, GOLD_L)
    # muzzle
    p.ell(512, 440, 64, 48, CREAM)
    p.ell(512, 414, 30, 21, C("2b1c12"))            # nose
    p.ell(502, 406, 10, 6, WHITE, 0.85)
    p.line(512, 434, 512, 452, 5, INK)
    # serene smirk: one corner lifted higher than the other
    p.arc(488, 446, 26, 0.15 * math.pi, 0.72 * math.pi, 6, INK)
    p.arc(540, 440, 24, 0.3 * math.pi, 0.85 * math.pi, 6, INK)
    p.ell(566, 456, 7, 7, INK)                      # smirk dimple
    # tongue tip peeking, utterly unbothered
    p.ell(528, 474, 15, 20, C("e58aa0"))
    p.line(528, 462, 528, 486, 3, C("c96a84"))
    # closed, blissful eyes + raised innocent brows
    p.arc(456, 378, 27, 0.12 * math.pi, 0.88 * math.pi, 8, INK)
    p.arc(568, 378, 27, 0.12 * math.pi, 0.88 * math.pi, 8, INK)
    p.arc(456, 344, 30, 1.15 * math.pi, 1.85 * math.pi, 7, GOLD_D)
    p.arc(568, 344, 30, 1.15 * math.pi, 1.85 * math.pi, 7, GOLD_D)
    # rosy cheeks
    p.ell(428, 428, 24, 15, C("f0a56b"), 0.65)
    p.ell(596, 428, 24, 15, C("f0a56b"), 0.65)
    # tilted halo
    p.ring(516, 238, 86, 24, 13, C("f2c14e"))
    p.ring(516, 238, 86, 24, 5, C("ffe08a"))
    for sx, sy in [(408, 222), (628, 206), (512, 188)]:
        p.line(sx - 13, sy, sx + 13, sy, 5, C("f2c14e"))
        p.line(sx, sy - 13, sx, sy + 13, 5, C("f2c14e"))

    # ---- fluff everywhere: on the dog, in the air, in drifts -------------
    fluff(p, 512, 282, 30, rng)                     # on top of the head
    fluff(p, 402, 330, 24, rng)                     # left ear
    fluff(p, 626, 318, 26, rng)                     # right ear
    fluff(p, 548, 404, 15, rng, shadow=False)       # on the nose bridge
    fluff(p, 466, 540, 22, rng)                     # shoulder
    fluff(p, 592, 724, 24, rng)                     # planted paw
    # airborne puffs + falling bits
    for _ in range(26):
        x = rng.uniform(60, 964)
        y = rng.uniform(90, 640)
        if 380 < x < 650 and 260 < y < 560:
            continue                                # keep the face clear
        fluff(p, x, y, rng.uniform(10, 30), rng, shadow=False)
    for _ in range(70):
        x = rng.uniform(30, 994)
        y = rng.uniform(60, 860)
        p.ell(x, y, rng.uniform(3, 8), rng.uniform(2.5, 6), FLUFF, 0.95)
    # drifts on sofa arms and floor
    for cx, cy, r in [(170, 496, 40), (854, 492, 44), (252, 640, 34),
                      (776, 636, 36), (150, 852, 56), (330, 884, 66),
                      (700, 888, 70), (884, 848, 54), (512, 912, 60),
                      (96, 760, 40), (936, 756, 42)]:
        fluff(p, cx, cy, r, rng)
    # a torn cushion corner that landed on the floor, still leaking
    p.poly([(792, 806), (872, 776), (896, 838), (816, 862)], SOFA_L)
    p.poly([(812, 812), (862, 792), (880, 830), (826, 848)], C("d9e8d8"))
    fluff(p, 856, 820, 30, rng)

    # ---- caption strip -----------------------------------------------------
    p.rr(72, 936, 880, 68, 20, C("fff8ea"))
    for x in range(100, 930, 28):                   # stitched border
        p.line(x, 946, x + 14, 946, 3, C("c0392b"), 0.75)
        p.line(x, 994, x + 14, 994, 3, C("c0392b"), 0.75)
    text(p, 512, 955, "It was like this when I got here.", 4.1, INK)

    return cv


def downsample(cv):
    """2x box downsample to 1024x1024."""
    w, h = cv.w // S, cv.h // S
    out = bytearray(w * h * 3)
    src = cv.px
    sw = cv.w
    for y in range(h):
        r0 = (2 * y) * sw * 3
        r1 = (2 * y + 1) * sw * 3
        orow = y * w * 3
        for x in range(w):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            o = orow + 3 * x
            out[o] = (src[i0] + src[i0 + 3] + src[i1] + src[i1 + 3]) >> 2
            out[o + 1] = (src[i0 + 1] + src[i0 + 4] + src[i1 + 1] + src[i1 + 4]) >> 2
            out[o + 2] = (src[i0 + 2] + src[i0 + 5] + src[i1 + 2] + src[i1 + 5]) >> 2
    return w, h, out


def write_png(path, w, h, rgb):
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    w, h, rgb = downsample(draw())
    n = write_png(os.path.join(out_dir, "entry.png"), w, h, rgb)
    print(f"wrote {os.path.join(out_dir, 'entry.png')} {w}x{h} {n} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
