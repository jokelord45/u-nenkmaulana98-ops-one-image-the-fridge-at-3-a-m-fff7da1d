#!/usr/bin/env python3
"""The Fridge at 3 A.M. -- one image, drawn with the standard library only.

The joke, readable at thumbnail size: the milk carton is the fridge's
night guard. Its flashlight beam has just caught the cake slice
tiptoeing away on its plate, fork in hand, crumbs trailing behind it,
both hands up. A wall clock reads 3:00, the fridge bulb glows against
the dark kitchen, and the pickles below gasp.

Writes a 1024x1024 PNG to /output/entry.png (falling back to
./output/entry.png when /output is not writable). No network, no
third-party libraries: a tiny scanline rasteriser plus a zlib PNG
encoder, rendered at 2x and box-downsampled for smooth edges.
"""

import math
import os
import struct
import zlib

S = 2            # supersampling factor
W = H = 1024     # final size
DW, DH = W * S, H * S

# Palette -----------------------------------------------------------------
INK = (24, 30, 58)        # deep navy outline
NIGHT = (10, 14, 38)      # dark kitchen
NIGHT2 = (22, 30, 66)
FRAME = (223, 235, 244)   # fridge door frame
FRAME_D = (168, 193, 212)
CAV_TOP = (196, 231, 238) # fridge cavity, lit by the bulb
CAV_BOT = (106, 160, 188)
SHELF = (240, 248, 252)
SHELF_D = (140, 175, 198)
BULB = (255, 224, 130)
GLOW = (255, 240, 190)
BEAM = (255, 226, 120)
WHITE = (255, 255, 255)
MILK_BLUE = (58, 124, 214)
MILK_BLUE_D = (36, 84, 160)
CAP = (30, 44, 96)
GOLD = (255, 196, 64)
CAKE_PINK = (255, 138, 168)
CAKE_PINK_D = (232, 92, 132)
CREAM = (255, 244, 214)
SPONGE = (255, 205, 120)
CHERRY = (214, 36, 64)
PICKLE = (110, 190, 92)
PICKLE_D = (66, 140, 62)
GLASS = (205, 238, 240)
CHEESE = (255, 196, 64)
CHEESE_D = (232, 160, 40)
JAM = (196, 44, 84)
KETCHUP = (214, 48, 48)
EGG = (255, 250, 238)
MIST = (235, 248, 252)
CHEEK = (255, 170, 170)


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.px = bytearray(DW * DH * 3)

    def _span(self, y, x0, x1, color, blend=0.0):
        """Fill one scanline span (device pixels), optionally blended."""
        if y < 0 or y >= DH:
            return
        x0 = max(0, x0)
        x1 = min(DW - 1, x1)
        if x1 < x0:
            return
        base = (y * DW + x0) * 3
        n = x1 - x0 + 1
        if blend <= 0.0:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            keep = 1.0 - blend
            r, g, b = color
            px = self.px
            for i in range(base, base + n * 3, 3):
                px[i] = int(px[i] * keep + r * blend)
                px[i + 1] = int(px[i + 1] * keep + g * blend)
                px[i + 2] = int(px[i + 2] * keep + b * blend)

    def rect(self, x, y, w, h, color, blend=0.0):
        x0, x1 = int(x * S), int((x + w) * S) - 1
        for yy in range(int(y * S), int((y + h) * S)):
            self._span(yy, x0, x1, color, blend)

    def rrect(self, x, y, w, h, r, color, blend=0.0):
        for yy in range(int(y * S), int((y + h) * S)):
            cy = yy / S
            dy = 0.0
            if cy < y + r:
                dy = (y + r) - cy
            elif cy > y + h - r:
                dy = cy - (y + h - r)
            inset = 0.0
            if dy > 0:
                inset = r - math.sqrt(max(0.0, r * r - dy * dy))
            self._span(yy, int((x + inset) * S), int((x + w - inset) * S) - 1,
                       color, blend)

    def ellipse(self, cx, cy, rx, ry, color, blend=0.0):
        for yy in range(int((cy - ry) * S), int((cy + ry) * S) + 1):
            t = ((yy / S) - cy) / ry
            if abs(t) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - t * t)
            self._span(yy, int((cx - dx) * S), int((cx + dx) * S) - 1,
                       color, blend)

    def poly(self, pts, color, blend=0.0):
        """Scanline polygon fill; pts are (x, y) in image coordinates."""
        ys = [p[1] for p in pts]
        n = len(pts)
        for yy in range(int(min(ys) * S), int(max(ys) * S) + 1):
            cy = yy / S
            xs = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= cy < y2) or (y2 <= cy < y1):
                    xs.append(x1 + (cy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(xs[i] * S), int(xs[i + 1] * S) - 1,
                           color, blend)

    def line(self, x1, y1, x2, y2, width, color, blend=0.0):
        """Thick round-capped line (a capsule)."""
        r = width / 2.0
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        for yy in range(int((min(y1, y2) - r) * S),
                        int((max(y1, y2) + r) * S) + 1):
            cy = yy / S
            # x-extent of the capsule on this scanline, sampled coarsely
            lo = hi = None
            x = min(x1, x2) - r
            x_end = max(x1, x2) + r
            step = 1.0 / S
            while x <= x_end:
                t = ((x - x1) * dx + (cy - y1) * dy) / length2
                t = max(0.0, min(1.0, t))
                px_, py_ = x1 + t * dx, y1 + t * dy
                if (x - px_) ** 2 + (cy - py_) ** 2 <= r * r:
                    if lo is None:
                        lo = x
                    hi = x
                x += step
            if lo is not None:
                self._span(yy, int(lo * S), int(hi * S), color, blend)

    def outline_ellipse(self, cx, cy, rx, ry, width, color):
        self.ellipse(cx, cy, rx, ry, color)
        self.ellipse(cx, cy, rx - width, ry - width, WHITE)

    def downsample(self):
        """Box-downsample DWxDH -> WxH, return rows of RGB bytes."""
        rows = []
        px = self.px
        for y in range(H):
            row = bytearray(W * 3)
            top = (2 * y) * DW * 3
            bot = (2 * y + 1) * DW * 3
            for x in range(W):
                i = x * 6
                o = x * 3
                for c in range(3):
                    row[o + c] = (px[top + i + c] + px[top + i + 3 + c] +
                                  px[bot + i + c] + px[bot + i + 3 + c]) // 4
            rows.append(bytes(row))
        return rows


def write_png(path, rows):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


# Face helpers -------------------------------------------------------------

def eyes(cv, cx, cy, gap, r, look_x=0, look_y=0, wide=False):
    for sgn in (-1, 1):
        ex = cx + sgn * gap
        cv.ellipse(ex, cy, r * (1.25 if wide else 1.0), r * 1.35, INK)
        cv.ellipse(ex, cy, r * (1.25 if wide else 1.0) - 3, r * 1.35 - 3, WHITE)
        cv.ellipse(ex + look_x, cy + look_y, r * 0.42, r * 0.5, INK)
        cv.ellipse(ex + look_x - r * 0.15, cy + look_y - r * 0.2,
                   r * 0.14, r * 0.16, WHITE)


def closed_eyes(cv, cx, cy, gap, r):
    for sgn in (-1, 1):
        ex = cx + sgn * gap
        cv.line(ex - r, cy, ex + r, cy + 3, 6, INK)


def mouth_o(cv, cx, cy, r):
    cv.ellipse(cx, cy, r, r * 1.25, INK)
    cv.ellipse(cx, cy + r * 0.35, r * 0.55, r * 0.5, (150, 60, 80))


def arm(cv, x1, y1, x2, y2, color, hand=WHITE):
    cv.line(x1, y1, x2, y2, 30, INK)
    cv.line(x1, y1, x2, y2, 19, color)
    cv.ellipse(x2, y2, 17, 17, INK)
    cv.ellipse(x2, y2, 13, 13, hand)


def shoe(cv, cx, cy, color=INK):
    cv.ellipse(cx, cy, 34, 15, color)
    cv.rect(cx - 34, cy - 4, 68, 8, color)


# Scene --------------------------------------------------------------------

def draw():
    cv = Canvas()

    # Dark kitchen behind the open fridge.
    for y in range(H):
        cv.rect(0, y, W, 1, lerp(NIGHT2, NIGHT, y / H))
    # A few sleepy stars / window dots in the dark corners.
    for sx, sy, sr in [(48, 90, 5), (70, 220, 4), (40, 420, 4), (972, 120, 5),
                       (950, 300, 4), (980, 520, 4), (55, 700, 4), (965, 760, 5)]:
        cv.ellipse(sx, sy, sr, sr, (150, 170, 220))

    # Fridge body: frame, then the lit cavity.
    cv.rrect(86, 34, 852, 956, 46, INK)
    cv.rrect(96, 44, 832, 936, 40, FRAME)
    cv.rrect(116, 64, 792, 896, 30, FRAME_D)
    for y in range(84, 940):
        t = (y - 84) / 856
        cv.rect(136, y, 752, 1, lerp(CAV_TOP, CAV_BOT, t))
    # Cavity side shading for depth.
    cv.poly([(136, 84), (196, 84), (176, 940), (136, 940)], (90, 140, 168), 0.55)
    cv.poly([(888, 84), (828, 84), (848, 940), (888, 940)], (90, 140, 168), 0.55)
    # Door handle on the frame's right edge.
    cv.rrect(892, 380, 22, 190, 11, INK)
    cv.rrect(897, 388, 12, 174, 6, FRAME_D)

    # The bulb: halo, socket, glowing globe, rays.
    for r, a in [(215, 0.16), (165, 0.20), (118, 0.26), (78, 0.34)]:
        cv.ellipse(512, 168, r, r * 0.82, GLOW, a)
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        cv.line(512 + 62 * math.cos(a), 168 + 52 * math.sin(a),
                512 + 86 * math.cos(a), 168 + 72 * math.sin(a), 7, GOLD)
    cv.rect(488, 84, 48, 40, INK)
    cv.rect(494, 88, 36, 32, (120, 130, 150))
    cv.ellipse(512, 168, 52, 58, INK)
    cv.ellipse(512, 168, 45, 51, BULB)
    cv.line(496, 196, 506, 158, 6, (214, 150, 40))
    cv.line(506, 158, 518, 158, 6, (214, 150, 40))
    cv.line(518, 158, 528, 196, 6, (214, 150, 40))
    cv.ellipse(494, 140, 12, 18, (255, 250, 220))

    # Wall clock reading 3:00, top-left of the cavity.
    cv.ellipse(248, 196, 62, 62, INK)
    cv.ellipse(248, 196, 54, 54, WHITE)
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        cv.ellipse(248 + 44 * math.sin(a), 196 - 44 * math.cos(a), 4, 4, INK)
    cv.line(248, 196, 248, 160, 9, INK)          # minute hand up
    cv.line(248, 196, 282, 196, 11, CHERRY)      # hour hand at 3
    cv.ellipse(248, 196, 8, 8, INK)

    # Top shelf with sleepy small fry.
    shelf(cv, 372)
    jam_jar(cv, 300, 372)
    eggs(cv, 512, 372)
    ketchup(cv, 716, 372)

    # Main shelf: the stage. Beam first so characters sit over its tail.
    shelf(cv, 712)
    cv.poly([(452, 566), (612, 430), (884, 452), (884, 712), (640, 712)],
            BEAM, 0.52)
    cv.ellipse(752, 584, 168, 138, BEAM, 0.34)

    milk_guard(cv)
    cake_slice(cv)

    # Crumb trail the cake left behind it.
    for cx, cy, r in [(560, 700, 9), (596, 688, 7), (528, 690, 6),
                      (622, 702, 6), (492, 702, 5)]:
        cv.ellipse(cx, cy, r, r * 0.8, SPONGE)
        cv.ellipse(cx - 2, cy - 2, r * 0.45, r * 0.35, CREAM)

    # Bottom floor: the audience.
    pickle_jar(cv, 286, 936)
    cheese(cv, 548, 936)
    yogurt(cv, 762, 936)

    # Cold mist pooling on the floor.
    for cx, cy, rx in [(300, 918, 190), (560, 932, 230), (760, 916, 120),
                       (440, 900, 150)]:
        cv.ellipse(cx, cy, rx, 26, MIST, 0.35)

    # Sparkles in the bulb light.
    for sx, sy, sr in [(392, 250, 13), (648, 226, 11), (806, 300, 10),
                       (210, 470, 9)]:
        cv.poly([(sx, sy - sr), (sx + sr * 0.3, sy - sr * 0.3),
                 (sx + sr, sy), (sx + sr * 0.3, sy + sr * 0.3),
                 (sx, sy + sr), (sx - sr * 0.3, sy + sr * 0.3),
                 (sx - sr, sy), (sx - sr * 0.3, sy - sr * 0.3)], GOLD)

    return cv


def shelf(cv, y):
    cv.rect(150, y, 724, 16, INK)
    cv.rect(150, y, 724, 10, SHELF)
    cv.rect(150, y + 10, 724, 6, SHELF_D)
    for x in range(190, 880, 64):   # shelf slats
        cv.rect(x, y + 2, 6, 6, SHELF_D)


def jam_jar(cv, cx, floor):
    cv.rrect(cx - 44, floor - 96, 88, 96, 16, INK)
    cv.rrect(cx - 38, floor - 90, 76, 84, 12, JAM)
    cv.rrect(cx - 48, floor - 116, 96, 26, 10, INK)
    cv.rrect(cx - 48, floor - 116, 96, 14, 7, GOLD)
    closed_eyes(cv, cx, floor - 58, 20, 10)
    cv.line(cx - 8, floor - 34, cx + 8, floor - 34, 6, INK)
    cv.ellipse(cx - 24, floor - 76, 8, 20, WHITE, 0.35)


def eggs(cv, cx, floor):
    cv.rrect(cx - 96, floor - 34, 192, 34, 10, INK)
    cv.rrect(cx - 90, floor - 30, 180, 24, 8, (196, 164, 120))
    for i, dx in enumerate((-60, 0, 60)):
        cv.ellipse(cx + dx, floor - 58, 34, 42, INK)
        cv.ellipse(cx + dx, floor - 58, 28, 36, EGG)
        closed_eyes(cv, cx + dx, floor - 56, 12, 7)


def ketchup(cv, cx, floor):
    cv.poly([(cx - 34, floor), (cx - 34, floor - 84), (cx - 14, floor - 118),
             (cx - 14, floor - 140), (cx + 14, floor - 140),
             (cx + 14, floor - 118), (cx + 34, floor - 84), (cx + 34, floor)],
            INK)
    cv.poly([(cx - 28, floor - 4), (cx - 28, floor - 82), (cx - 10, floor - 112),
             (cx + 10, floor - 112), (cx + 28, floor - 82), (cx + 28, floor - 4)],
            KETCHUP)
    cv.rect(cx - 16, floor - 152, 32, 18, INK)
    cv.rect(cx - 16, floor - 152, 32, 9, GOLD)
    closed_eyes(cv, cx, floor - 66, 15, 8)
    cv.ellipse(cx, floor - 40, 9, 6, INK)


def milk_guard(cv):
    """Left of stage: milk carton in a guard's cap, flashlight raised."""
    x0, x1, top, floor = 212, 424, 452, 712
    cx = (x0 + x1) // 2
    # Legs and shoes first (behind the carton).
    cv.line(cx - 52, floor - 26, cx - 58, floor - 4, 26, INK)
    cv.line(cx + 52, floor - 26, cx + 62, floor - 4, 26, INK)
    shoe(cv, cx - 62, floor - 2)
    shoe(cv, cx + 70, floor - 2)
    # Left arm on hip.
    arm(cv, x0 + 6, 596, x0 - 34, 652, MILK_BLUE)
    # Carton body with gable top.
    cv.poly([(x0, floor - 24), (x0, top + 66), (cx, top - 6),
             (x1, top + 66), (x1, floor - 24)], INK)
    cv.poly([(x0 + 8, floor - 30), (x0 + 8, top + 70), (cx, top + 4),
             (x1 - 8, top + 70), (x1 - 8, floor - 30)], WHITE)
    # Gable shading + ridge.
    cv.poly([(cx, top + 4), (x1 - 8, top + 70), (cx, top + 70)],
            (214, 232, 246))
    cv.line(x0 + 8, top + 70, x1 - 8, top + 70, 7, MILK_BLUE_D)
    # Blue label band with a cow-spot badge.
    cv.rect(x0 + 8, 612, x1 - x0 - 16, 76, MILK_BLUE)
    cv.ellipse(cx, 650, 34, 30, WHITE)
    cv.ellipse(cx - 12, 642, 11, 8, INK)
    cv.ellipse(cx + 13, 656, 9, 7, INK)
    cv.ellipse(cx + 2, 640, 6, 5, INK)
    # Stern guard face, eyes locked on the cake (to the right).
    eyes(cv, cx, 556, 42, 21, look_x=9, look_y=2)
    cv.line(cx - 66, 516, cx - 22, 532, 11, INK)   # angry brows
    cv.line(cx + 66, 516, cx + 22, 532, 11, INK)
    cv.line(cx - 24, 598, cx + 24, 598, 9, INK)    # flat, unimpressed mouth
    cv.ellipse(cx - 78, 586, 16, 10, CHEEK, 0.8)
    # Guard cap perched on the gable.
    cv.ellipse(cx, top + 6, 84, 40, INK)
    cv.ellipse(cx, top + 2, 76, 34, CAP)
    cv.ellipse(cx + 66, top + 26, 52, 13, INK)     # brim toward the cake
    cv.ellipse(cx, top - 8, 15, 15, GOLD)          # badge
    cv.ellipse(cx, top - 8, 7, 7, (255, 230, 150))
    # Right arm holding the flashlight, beam already drawn behind.
    arm(cv, x1 - 4, 590, 452, 566, MILK_BLUE)
    cv.poly([(438, 544), (486, 552), (482, 588), (436, 584)], INK)
    cv.poly([(444, 550), (480, 556), (477, 582), (442, 578)], (90, 100, 120))
    cv.ellipse(484, 570, 10, 19, BULB)


def cake_slice(cv):
    """Right of stage: cake slice caught mid-sneak, hands up, fork in hand."""
    floor = 712
    # Plate it is tiptoeing away on, one shoe off the edge.
    cv.ellipse(742, floor - 8, 158, 26, INK)
    cv.ellipse(742, floor - 12, 150, 22, WHITE)
    cv.ellipse(742, floor - 12, 108, 14, (214, 232, 246))
    cv.line(700, floor - 40, 688, floor - 14, 24, INK)
    cv.line(792, floor - 40, 826, floor - 22, 24, INK)
    shoe(cv, 680, floor - 8, CHERRY)
    shoe(cv, 838, floor - 18, CHERRY)

    # The slice: tip pointing left (its escape direction), crust at right.
    tip = (588, 560)
    top_r = (856, 448)
    bot_r = (856, 676)
    bot_l = (640, 676)
    cv.poly([tip, top_r, bot_r, bot_l], INK)
    cv.poly([(600, 562), (848, 460), (848, 668), (648, 668)], SPONGE)
    # Layer stripes following the wedge.
    cv.poly([(624, 592), (848, 522), (848, 556), (648, 620)], CREAM)
    cv.poly([(640, 632), (848, 590), (848, 620), (656, 652)], CAKE_PINK)
    # Pink frosting cap with drips along the top edge.
    cv.poly([(600, 562), (848, 460), (848, 512), (640, 596)], CAKE_PINK)
    for t in (0.08, 0.3, 0.52, 0.74, 0.94):
        dx = 600 + (848 - 600) * t
        dy = 562 + (460 - 562) * t + 34
        cv.ellipse(dx, dy, 17, 24, CAKE_PINK)
    cv.poly([(848, 460), (848, 668), (824, 668), (824, 474)], CAKE_PINK_D)
    # Cherry on top, stem up in alarm.
    cv.line(806, 452, 828, 404, 8, PICKLE_D)
    cv.ellipse(800, 468, 34, 34, INK)
    cv.ellipse(800, 468, 28, 28, CHERRY)
    cv.ellipse(788, 454, 9, 12, (255, 170, 180))

    # Guilty face: wide eyes darting back at the guard, wobbly mouth.
    eyes(cv, 756, 566, 40, 23, look_x=-10, look_y=-3, wide=True)
    cv.line(700, 516, 734, 506, 9, INK)     # raised brows
    cv.line(812, 516, 778, 506, 9, INK)
    mouth_o(cv, 756, 622, 15)
    cv.ellipse(682, 606, 17, 11, CHEEK, 0.9)
    cv.ellipse(830, 606, 17, 11, CHEEK, 0.9)
    # Sweat drops flying.
    for sx, sy in [(656, 492), (852, 540), (690, 452)]:
        cv.poly([(sx, sy - 20), (sx + 13, sy + 8), (sx - 13, sy + 8)],
                (120, 200, 240))
        cv.ellipse(sx, sy + 8, 13, 11, (120, 200, 240))

    # Both hands up. Left hand still grips the fork, bite on its tines.
    arm(cv, 664, 620, 606, 520, CAKE_PINK_D, hand=CREAM)
    arm(cv, 842, 612, 896, 516, CAKE_PINK_D, hand=CREAM)
    cv.line(606, 520, 566, 452, 10, (150, 162, 180))       # fork handle
    for dx in (-14, 0, 14):
        cv.line(566 + dx, 452, 560 + dx, 414, 7, (150, 162, 180))
    cv.ellipse(560, 428, 26, 20, SPONGE)                    # the stolen bite
    cv.ellipse(552, 420, 16, 11, CAKE_PINK)

    # The "!" of being caught, tucked between shelf and cherry.
    cv.rrect(676, 386, 24, 52, 11, INK)
    cv.rrect(682, 392, 12, 40, 6, GOLD)
    cv.ellipse(688, 456, 15, 15, INK)
    cv.ellipse(688, 456, 9, 9, GOLD)


def pickle_jar(cv, cx, floor):
    cv.rrect(cx - 92, floor - 172, 184, 172, 26, INK)
    cv.rrect(cx - 84, floor - 164, 168, 156, 20, GLASS)
    cv.rrect(cx - 98, floor - 200, 196, 36, 12, INK)
    cv.rrect(cx - 98, floor - 200, 196, 18, 9, MILK_BLUE)
    for dx, dy, tilt in [(-46, -96, -8), (6, -84, 4), (52, -100, 10)]:
        px, py = cx + dx, floor + dy
        cv.ellipse(px, py, 30, 78, INK)
        cv.ellipse(px, py, 24, 72, PICKLE)
        for bx, by in [(-10, -34), (9, -8), (-8, 22), (10, 44)]:
            cv.ellipse(px + bx, py + by, 5, 7, PICKLE_D)
        eyes(cv, px, py - 44, 12, 8, look_x=3, look_y=-4, wide=True)
        mouth_o(cv, px, py - 14, 8)
    cv.ellipse(cx - 58, floor - 150, 12, 52, WHITE, 0.4)


def cheese(cv, cx, floor):
    # A tall wedge, tip at the left, gasping up at the arrest.
    cv.poly([(cx - 124, floor - 12), (cx + 104, floor - 158),
             (cx + 104, floor)], INK)
    cv.poly([(cx - 108, floor - 16), (cx + 96, floor - 146),
             (cx + 96, floor - 8)], CHEESE)
    cv.poly([(cx + 96, floor - 146), (cx + 118, floor - 132),
             (cx + 118, floor - 8), (cx + 96, floor - 8)], CHEESE_D)
    for hx, hy, hr in [(-52, -34, 16), (18, -30, 13), (62, -96, 11),
                       (-6, -70, 10)]:
        cv.ellipse(cx + hx, floor + hy, hr, hr * 0.8, CHEESE_D)
    eyes(cv, cx + 44, floor - 108, 24, 15, look_x=6, look_y=-5, wide=True)
    mouth_o(cv, cx + 44, floor - 72, 10)
    arm(cv, cx - 70, floor - 44, cx - 116, floor - 96, CHEESE_D, hand=CREAM)


def yogurt(cv, cx, floor):
    cv.poly([(cx - 66, floor), (cx - 78, floor - 150), (cx + 78, floor - 150),
             (cx + 66, floor)], INK)
    cv.poly([(cx - 58, floor - 8), (cx - 69, floor - 142), (cx + 69, floor - 142),
             (cx + 58, floor - 8)], WHITE)
    cv.rrect(cx - 84, floor - 172, 168, 30, 12, INK)
    cv.rrect(cx - 84, floor - 172, 168, 16, 8, CAKE_PINK)
    cv.ellipse(cx, floor - 38, 36, 28, CAKE_PINK)
    cv.ellipse(cx, floor - 42, 12, 12, CHERRY)
    eyes(cv, cx, floor - 114, 26, 15, look_x=-6, look_y=-4, wide=True)
    mouth_o(cv, cx, floor - 84, 10)
    arm(cv, cx + 70, floor - 96, cx + 118, floor - 154, CAKE_PINK_D, hand=CREAM)


def main():
    rows = draw().downsample()
    for path in ("/output/entry.png", os.path.join("output", "entry.png")):
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            size = write_png(path, rows)
            print(f"wrote {path}: {W}x{H}, {size} bytes")
            return
        except OSError:
            continue
    raise SystemExit("could not write entry.png")


if __name__ == "__main__":
    main()
