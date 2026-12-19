"""Procedurally animated 2D illustrations. No stock footage or borrowed creator assets."""

from __future__ import annotations

import math
import random
from functools import lru_cache
from typing import Any

from PIL import Image, ImageDraw, ImageFilter


W, H = 540, 960
BASE = (7, 17, 31)
MINT = (86, 224, 194)
GOLD = (244, 184, 96)
PALE = (220, 237, 244)


@lru_cache(maxsize=32)
def _background(seed: int) -> Image.Image:
    randomizer = random.Random(seed)
    image = Image.new("RGB", (W, H), BASE)
    draw = ImageDraw.Draw(image, "RGBA")
    # Soft broad glow and a fine star/grid layer create depth without a static photo.
    draw.ellipse((15, 180, 535, 700), fill=(32, 100, 125, 26))
    draw.ellipse((130, 380, 460, 720), fill=(34, 55, 119, 24))
    for _ in range(75):
        x = randomizer.randrange(W)
        y = randomizer.randrange(H)
        r = randomizer.choice((1, 1, 2))
        draw.ellipse((x-r, y-r, x+r, y+r), fill=(188, 225, 233, randomizer.randrange(25, 100)))
    return image.filter(ImageFilter.GaussianBlur(0.45))


def _planet(draw: ImageDraw.ImageDraw, t: float, rings: bool = False, color: tuple[int, int, int] = MINT) -> None:
    cx, cy = 270 + 14 * math.sin(t * 0.7), 485 + 10 * math.sin(t * 0.45)
    radius = 132
    if rings:
        draw.ellipse((cx-218, cy-83, cx+218, cy+90), outline=(*GOLD, 150), width=17)
        draw.ellipse((cx-202, cy-74, cx+202, cy+76), outline=(255, 238, 197, 90), width=5)
    draw.ellipse((cx-radius+12, cy-radius+14, cx+radius+12, cy+radius+14), fill=(1, 7, 16, 150))
    draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), fill=(*color, 240), outline=(231, 249, 248, 205), width=3)
    for i in range(5):
        y = cy - 92 + i * 42 + 8 * math.sin(t * 1.2 + i)
        draw.arc((cx-radius+10, y-24, cx+radius-10, y+24), start=195, end=345, fill=(5, 40, 60, 120), width=9)
    angle = t * 0.75
    mx, my = cx + 187 * math.cos(angle), cy + 187 * math.sin(angle) * 0.36
    draw.ellipse((mx-16, my-16, mx+16, my+16), fill=(*GOLD, 245), outline=(255, 250, 225, 220), width=3)


def _atom(draw: ImageDraw.ImageDraw, t: float) -> None:
    cx, cy = 270, 480
    for i, angle in enumerate((0.15, 0.83, 1.55)):
        axis = math.degrees(angle)
        draw.ellipse((cx-190, cy-78, cx+190, cy+78), outline=(86, 224, 194, 130), width=5)
        # Drawing the orbit on a small layer gives the ellipses a rotating perspective.
        layer = Image.new("RGBA", (420, 210), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.ellipse((30, 42, 390, 168), outline=(86, 224, 194, 150), width=5)
        layer = layer.rotate(axis + t * 28, resample=Image.Resampling.BICUBIC)
        canvas = draw._image if hasattr(draw, "_image") else None
        if canvas is not None:
            canvas.alpha_composite(layer, (cx-210, cy-105))
        phase = t * 2.5 + i * 2.1
        px = cx + 178 * math.cos(phase)
        py = cy + 72 * math.sin(phase)
        draw.ellipse((px-12, py-12, px+12, py+12), fill=(*GOLD, 245))
    draw.ellipse((cx-29, cy-29, cx+29, cy+29), fill=(*GOLD, 240))


def _lightpath(draw: ImageDraw.ImageDraw, t: float) -> None:
    sx, sy, ex, ey = 118, 362, 423, 594
    draw.ellipse((sx-72, sy-72, sx+72, sy+72), fill=(244, 184, 96, 235))
    draw.ellipse((sx-114, sy-114, sx+114, sy+114), outline=(244, 184, 96, 85), width=4)
    draw.line((sx, sy, ex, ey), fill=(255, 246, 201, 145), width=6)
    phase = (t % 3.3) / 3.3
    px, py = sx + (ex-sx) * phase, sy + (ey-sy) * phase
    draw.ellipse((px-15, py-15, px+15, py+15), fill=(255, 255, 236, 255))
    draw.ellipse((ex-84, ey-84, ex+84, ey+84), fill=(72, 146, 173, 245), outline=(202, 232, 237, 230), width=5)
    draw.arc((ex-83, ey-84, ex+85, ey+84), 200, 340, fill=(74, 214, 176, 230), width=15)


def _sunset(draw: ImageDraw.ImageDraw, t: float) -> None:
    horizon = 637
    sun_y = 455 + min(1.0, t/18.0) * 155
    draw.ellipse((101, sun_y-114, 439, sun_y+224), fill=(70, 126, 194, 56))
    draw.ellipse((143, sun_y-78, 397, sun_y+176), fill=(244, 184, 96, 235))
    for i in range(5):
        y = horizon + i * 36
        draw.line((0, y, W, y), fill=(86, 224, 194, 42-i*5), width=3)
    draw.polygon([(0, horizon+50), (96, horizon-18), (195, horizon+26), (330, horizon-12), (540, horizon+78), (540, H), (0, H)], fill=(18, 30, 48, 255))
    draw.line((0, horizon+44, W, horizon+44), fill=(100, 176, 198, 190), width=5)


def _tilt(draw: ImageDraw.ImageDraw, t: float) -> None:
    layer = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.ellipse((25, 125, 375, 275), outline=(*GOLD, 210), width=13)
    ld.ellipse((121, 89, 279, 311), fill=(71, 195, 206, 240), outline=(230, 252, 245, 230), width=4)
    rotated = layer.rotate(20 * math.sin(t * .6), resample=Image.Resampling.BICUBIC)
    canvas = draw._image if hasattr(draw, "_image") else None
    if canvas is not None:
        canvas.alpha_composite(rotated, (70, 285))
    draw.arc((95, 240, 445, 730), 214, 332, fill=(114, 191, 214, 110), width=4)


def _storm(draw: ImageDraw.ImageDraw, t: float) -> None:
    cx, cy = 274, 487
    draw.ellipse((cx-202, cy-154, cx+202, cy+154), fill=(181, 133, 90, 235), outline=(237, 213, 175, 200), width=5)
    for i in range(8):
        y = cy-115 + i*32 + 7*math.sin(t+i)
        draw.arc((cx-191, y-17, cx+192, y+20), 190, 350, fill=(244, 184, 96, 140), width=11)
    angle = t * .6
    px, py = cx + 72 * math.cos(angle), cy + 38 * math.sin(angle)
    draw.ellipse((px-66, py-36, px+66, py+36), fill=(191, 58, 72, 245), outline=(255, 182, 143, 230), width=4)
    draw.arc((px-50, py-28, px+50, py+29), 180, 352, fill=(255, 231, 202, 215), width=3)


def _pulse(draw: ImageDraw.ImageDraw, t: float) -> None:
    centers = ((150, 468), (270, 374), (390, 468))
    for i, (cx, cy) in enumerate(centers):
        pulse = 1 + 0.09 * math.sin(t * 5 - i * 1.4)
        radius = int(48 * pulse)
        draw.ellipse((cx-radius-11, cy-radius-11, cx+radius+11, cy+radius+11), outline=(86, 224, 194, 80), width=4)
        draw.ellipse((cx-radius, cy-radius, cx+radius, cy+radius), fill=(28, 143, 139, 220), outline=(220, 255, 245, 230), width=4)
        draw.line((cx-19, cy, cx-5, cy+14, cx+22, cy-20), fill=(255, 239, 200, 245), width=7)
    for a, b in ((0, 1), (1, 2)):
        draw.line((*centers[a], *centers[b]), fill=(86, 224, 194, 100), width=3)


def _terrain(draw: ImageDraw.ImageDraw, t: float) -> None:
    for i in range(8):
        y = 430 + i * 46
        wiggle = 13 * math.sin(t * .4 + i)
        pts = [(x, int(y + wiggle + 21*math.sin(x/65 + i*.7))) for x in range(-30, W+31, 12)]
        draw.line(pts, fill=(86, 224, 194, max(35, 135-i*11)), width=3)
    points = [(62, 680), (155, 617), (205, 653), (299, 578), (378, 610), (485, 529)]
    draw.line(points, fill=(244, 184, 96, 210), width=5, joint="curve")
    progress = (t % 5) / 5
    ix = min(len(points)-2, int(progress*(len(points)-1)))
    local = progress*(len(points)-1)-ix
    px = points[ix][0] + (points[ix+1][0]-points[ix][0])*local
    py = points[ix][1] + (points[ix+1][1]-points[ix][1])*local
    draw.ellipse((px-11, py-11, px+11, py+11), fill=(255, 245, 208, 245))


def _constellation(draw: ImageDraw.ImageDraw, t: float) -> None:
    nodes = [(95, 520), (184, 399), (271, 470), (367, 346), (449, 500), (326, 630), (167, 648)]
    edges = [(0, 1), (1, 2), (2, 3), (3, 4), (2, 5), (5, 6), (6, 0)]
    for a, b in edges:
        draw.line((*nodes[a], *nodes[b]), fill=(86, 224, 194, 115), width=3)
    for index, (x, y) in enumerate(nodes):
        r = int(8 + 4 * (1 + math.sin(t * 2 + index)))
        draw.ellipse((x-r, y-r, x+r, y+r), fill=(*GOLD, 235))


MOTIFS = {
    "planet": _planet,
    "rings": lambda draw, t: _planet(draw, t, rings=True, color=(135, 166, 190)),
    "orbit": lambda draw, t: _planet(draw, t, rings=True),
    "constellation": _constellation,
    "lightpath": _lightpath,
    "sunset": _sunset,
    "tilt": _tilt,
    "storm": _storm,
    "pulse": _pulse,
    "terrain": _terrain,
    "science": _atom,
    "geography": _terrain,
    "nature": _pulse,
    "history": _constellation,
    "space": _planet,
}


def draw_visual_frame(idea: dict[str, Any], frame_number: int, fps: int, seed: int) -> bytes:
    t = frame_number / fps
    background = _background(seed).copy().convert("RGBA")
    draw = ImageDraw.Draw(background, "RGBA")
    # Subtle moving bands mark scene changes without replacing the visual with a text card.
    pulse = 0.5 + 0.5 * math.sin(t * 0.8)
    y = int(160 + 18 * math.sin(t * .6))
    draw.line((28, y, W-28, y), fill=(86, 224, 194, 24 + int(26*pulse)), width=2)
    motif = idea.get("visual", "orbit")
    MOTIFS.get(motif, _constellation)(draw, t)
    # A travelling progress bead and scene markers keep movement visible throughout narration.
    progress = (t % 18.0) / 18.0
    px = 38 + (W-76) * progress
    draw.line((38, 895, W-38, 895), fill=(190, 220, 228, 45), width=3)
    draw.ellipse((px-8, 887, px+8, 903), fill=(*MINT, 240))
    for marker in (0.25, 0.58, 0.88):
        x = 38 + (W-76) * marker
        draw.ellipse((x-5, 890, x+5, 900), fill=(244, 184, 96, 180))
    return background.convert("RGB").tobytes()
