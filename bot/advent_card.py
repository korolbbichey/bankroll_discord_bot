"""
The picture of /advent: a cardboard advent calendar hung on the winter quest board. Each day is a perforated door;
an opened door hangs open on its hinge and shows what was inside, a missed day is sealed with a stamp, today's door
is gold foil. Under the doors is the New Year's door, with a punched hole for every box opened so far.
"""

import math
import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFilter

from . import terminal as t
from .profile_card import _font
from .quest_card import (FADED, INK, NOTE, P, RED_INK, S, W, _board, _drop, _foil, _holes, _holly, _label, _paper,
                         _pin, _png, _snowfall, _stamp, _star)

GREEN = (22, 74, 50)
DOOR_RED, DOOR_CREAM, DOOR_GREEN = (164, 32, 40), (236, 226, 200), (30, 96, 64)
CREAM_INK, GOLD_INK = (250, 244, 228), (74, 48, 6)
COLS = 6


@dataclass
class DoorView:
    day: int             # the day of December, 14-31
    state: str           # opened, missed, today or locked
    kind: str = "coins"  # what's inside: coins, material, effect, golden or badge
    label: str = ""      # "+300", "Frost frame"


@dataclass
class AdventData:
    date: str                                # "Wed, Dec 16"
    doors: list[DoorView] = field(default_factory=list)
    need: int = 12                           # doors needed for the New Year's door
    final_coins: int = 5000
    final_badge: str = "Winter 2027"
    final_in: str = "in 16 days"
    final_note: str | None = None            # in place of the count of doors: "opened · happy New Year!"


# ---------- what's inside a door ----------

def _prize(d, kind: str, cx: float, cy: float):
    """A small picture of the prize, centred on (cx, cy)."""
    if kind == "coins":
        for i in range(3):  # a short stack of coins
            y = cy + 10 - i * 8
            d.ellipse(P(cx - 20, y - 7, cx + 20, y + 7), fill=(150, 108, 30, 255))
            d.ellipse(P(cx - 20, y - 9, cx + 20, y + 5), fill=(232, 186, 70, 255), outline=(170, 124, 36, 255),
                      width=S)
        d.ellipse(P(cx - 12, cy - 21, cx + 12, cy - 13), outline=(255, 232, 150, 255), width=S)
    elif kind == "effect":  # a dark card with golden snow on it
        d.rounded_rectangle(P(cx - 28, cy - 18, cx + 28, cy + 18), radius=4 * S, fill=(30, 30, 36, 255),
                            outline=(214, 176, 96, 255), width=S)
        for x, y in ((-18, -9), (-6, -12), (6, -3), (19, -10), (-12, 4), (14, 7), (0, 10), (-21, 11)):
            d.ellipse(P(cx + x - 1.8, cy + y - 1.8, cx + x + 1.8, cy + y + 1.8), fill=(255, 214, 110, 255))
    elif kind == "material":  # a small green card with its ribbon
        d.rounded_rectangle(P(cx - 28, cy - 18, cx + 28, cy + 18), radius=4 * S, fill=(22, 76, 48, 255),
                            outline=(214, 176, 96, 255), width=S)
        d.polygon(P(cx - 27, cy - 2, cx - 12, cy - 17, cx - 4, cy - 17, cx - 27, cy + 6), fill=(170, 30, 40, 255))
        d.rounded_rectangle(P(cx + 10, cy - 9, cx + 21, cy - 1), radius=2 * S, fill=(226, 188, 104, 255))
    elif kind == "golden":
        d.rectangle(P(cx - 26, cy - 15, cx + 26, cy + 15), fill=(214, 172, 70, 255), outline=(255, 232, 150, 255),
                    width=S)
        d.polygon(_star(cx, cy, 11, 4.5), fill=(130, 92, 24, 255))
    elif kind == "badge":
        d.polygon(P(cx - 10, cy + 2, cx - 16, cy + 24, cx - 4, cy + 18), fill=(176, 24, 36, 255))
        d.polygon(P(cx + 10, cy + 2, cx + 16, cy + 24, cx + 4, cy + 18), fill=(176, 24, 36, 255))
        d.ellipse(P(cx - 16, cy - 20, cx + 16, cy + 12), fill=(214, 172, 70, 255), outline=(255, 232, 150, 255),
                  width=S)
        d.polygon(_star(cx, cy - 4, 10, 4), fill=(255, 246, 210, 255))


def _unit(turn: float) -> tuple[float, float]:
    return math.cos(turn * 2 * math.pi), math.sin(turn * 2 * math.pi)


# ---------- the doors ----------

def _door_color(day: int):
    return (DOOR_RED, DOOR_CREAM, DOOR_GREEN)[(day * 2 + day // COLS) % 3]


def _perforation(d, x0, y0, x1, y1, color):
    """The cut line round a door: short dashes, as on a real calendar."""
    step, dash = 9, 5
    for x in range(int(x0), int(x1), step):
        d.line(P(x, y0, min(x + dash, x1), y0), fill=color, width=int(1.5 * S))
        d.line(P(x, y1, min(x + dash, x1), y1), fill=color, width=int(1.5 * S))
    for y in range(int(y0), int(y1), step):
        d.line(P(x0, y, x0, min(y + dash, y1)), fill=color, width=int(1.5 * S))
        d.line(P(x1, y, x1, min(y + dash, y1)), fill=color, width=int(1.5 * S))


def _closed_door(piece: Image.Image, door: DoorView, x: float, y: float, w: float, h: float):
    d = ImageDraw.Draw(piece)
    if door.state == "today":
        foil = _foil(int(w), int(h))
        piece.alpha_composite(foil, (int(x * S), int(y * S)))
        ink, sub = GOLD_INK, GOLD_INK
    else:
        color = _door_color(door.day)
        d.rectangle(P(x, y, x + w, y + h), fill=color + (255,))
        ink = INK if color == DOOR_CREAM else CREAM_INK
        sub = FADED if color == DOOR_CREAM else (230, 210, 200)
    number_ink = ink + ((255,) if door.state != "missed" else (90,))  # a sealed door's number shows faintly
    d.text(((x + w / 2) * S, (y + h / 2 + 12) * S), str(door.day), font=_font(44, "ExtraBold"),
           fill=number_ink, anchor="ms")
    if door.state == "today":
        t.text(d, (x + w / 2, y + 24), "TODAY", 12, ink, bold=True, anchor="ms")
        t.text(d, (x + w / 2, y + h - 14), "/advent", 12, sub, anchor="ms")
    else:
        t.text(d, (x + w / 2, y + 24), "DEC", 11, sub, anchor="ms")
    _perforation(d, x, y, x + w, y + h, (0, 0, 0, 90) if door.state != "today" else (110, 76, 20, 200))
    if door.state == "missed":
        shade = Image.new("RGBA", (int(w * S), int(h * S)), (16, 20, 18, 140))
        piece.alpha_composite(shade, (int(x * S), int(y * S)))
        stamp = _stamp("MISSED", (244, 240, 232), size=19, angle=-16)
        piece.alpha_composite(stamp, (int((x + w / 2) * S - stamp.width / 2), int((y + h / 2) * S - stamp.height / 2)))


def _open_door(piece: Image.Image, door: DoorView, x: float, y: float, w: float, h: float):
    """The door swung open on its left hinge: a dark box with the prize, the flap seen edge-on to the left."""
    d = ImageDraw.Draw(piece)
    d.rectangle(P(x, y, x + w, y + h), fill=(30, 22, 16, 255))  # inside of the box
    inner = Image.new("RGBA", piece.size)
    ImageDraw.Draw(inner).rectangle(P(x, y, x + w, y + 12), fill=(0, 0, 0, 160))
    ImageDraw.Draw(inner).rectangle(P(x, y, x + 10, y + h), fill=(0, 0, 0, 120))
    piece.alpha_composite(inner.filter(ImageFilter.GaussianBlur(4 * S)))
    d.rectangle(P(x + 6, y + 6, x + w - 6, y + h - 6), fill=(56, 42, 30, 255))
    d = ImageDraw.Draw(piece)
    _prize(d, door.kind, x + w / 2, y + h / 2 - 10)
    size = 13
    # long names get a smaller print; the next door's open flap covers the last 10 px of this one
    while size > 9 and t.width(door.label, size, True) > w - 30:
        size -= 1
    t.text(d, (x + w / 2, y + h - 16), door.label, size, (246, 232, 200), bold=True, anchor="ms")
    # the flap: the door's back, turned out towards us, narrow because it's seen at an angle
    color = tuple(int(c * 0.82) for c in _door_color(door.day))
    flap = [(x, y), (x - 26, y - 8), (x - 26, y + h + 8), (x, y + h)]
    shadow = Image.new("RGBA", piece.size)
    ImageDraw.Draw(shadow).polygon(P(*[v for p in flap for v in p]), fill=(0, 0, 0, 110))
    piece.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(3 * S)), (int(-4 * S), int(4 * S)))
    d = ImageDraw.Draw(piece)
    d.polygon(P(*[v for p in flap for v in p]), fill=color + (255,))
    d.line(P(x, y, x, y + h), fill=(0, 0, 0, 140), width=S)
    d.line(P(x - 26, y - 8, x - 26, y + h + 8), fill=tuple(min(255, c + 40) for c in color) + (255,), width=S)


def _final_door(piece: Image.Image, data: AdventData, opened: int, x: float, y: float, w: float, h: float):
    d = ImageDraw.Draw(piece)
    d.rectangle(P(x, y, x + w, y + h), fill=(14, 22, 44, 255))
    rng = random.Random(5)  # a night sky, the same each time
    for _ in range(80):
        sx, sy, r = x + rng.uniform(6, w - 6), y + rng.uniform(6, h - 24), rng.uniform(0.6, 1.6)
        d.ellipse(P(sx - r, sy - r, sx + r, sy + r), fill=(255, 255, 255, rng.randint(90, 210)))
    # a snowy roofline along the bottom
    d.rectangle(P(x, y + h - 6, x + w, y + h), fill=(232, 238, 248, 255))
    sx = x
    while sx < x + w:  # drifts, not a flat band
        r = rng.uniform(10, 22)
        right = min(sx + 2 * r, x + w)
        d.pieslice(P(sx, y + h - 6 - r * 0.55, right, y + h - 6 + r * 0.55), 180, 360, fill=(232, 238, 248, 255))
        sx += r * 1.6
    _perforation(d, x, y, x + w, y + h, (200, 210, 230, 120))
    t.text(d, (x + 26, y + 34), "JAN 1  ·  THE NEW YEAR'S DOOR", 14, (242, 194, 48), bold=True)
    d.text(((x + 26) * S, (y + 70) * S), f"{data.final_coins:,} coins + {data.final_badge} badge",
           font=_font(28, "ExtraBold"), fill=(246, 246, 252, 255), anchor="ls")
    have = min(opened, data.need)
    _holes(piece, x + 36, y + 98, have, data.need, 24, (170, 180, 210))
    note = data.final_note or ("it's yours on Jan 1" if opened >= data.need
                               else f"open {data.need} doors  ·  {opened} so far")
    t.text(d, (x + 36 + data.need * 24 + 6, y + 103), note, 13, (200, 206, 226))
    t.text(d, (x + w - 26, y + 36), data.final_in, 14, (160, 200, 255), bold=True, anchor="rs")


# ---------- the picture ----------

def render_advent(data: AdventData) -> bytes:
    rows = -(-len(data.doors) // COLS)
    dw, dh, gap = 124, 128, 16
    pad = 44
    cal_w = COLS * dw + (COLS - 1) * gap + pad * 2
    head, foot = 112, 186
    cal_h = head + rows * dh + (rows - 1) * gap + foot
    top = 78
    h = top + 70 + cal_h + 50
    img = _board(W, h, True)

    cal = _paper(cal_w, cal_h, GREEN)
    d = ImageDraw.Draw(cal)
    d.rectangle(P(12, 12, cal_w - 12, cal_h - 12), outline=(214, 176, 80, 255), width=2 * S)
    d.rectangle(P(18, 18, cal_w - 18, cal_h - 18), outline=(214, 176, 80, 120), width=S)
    t.text(d, (pad, 52), "BANKROLL", 13, (214, 176, 80), bold=True)
    d.text((pad * S, 92 * S), "Winter Calendar", font=_font(36, "ExtraBold"), fill=(250, 244, 228, 255), anchor="ls")
    opened = sum(door.state == "opened" for door in data.doors)
    d.text(((cal_w - pad) * S, 92 * S), f"{opened} / {len(data.doors)}", font=_font(32, "ExtraBold"),
           fill=(242, 194, 48, 255), anchor="rs")
    t.text(d, (cal_w - pad, 52), "OPENED", 12, (190, 214, 196), bold=True, anchor="rs")

    for i, door in enumerate(data.doors):
        x = pad + (i % COLS) * (dw + gap)
        y = head + (i // COLS) * (dh + gap)
        if door.state == "opened":
            _open_door(cal, door, x, y, dw, dh)
        else:
            _closed_door(cal, door, x, y, dw, dh)
    _final_door(cal, data, opened, pad, cal_h - foot + 24, cal_w - pad * 2, foot - 58)

    cx = (W - cal_w) / 2
    _drop(img, cal, cx, top + 60, 0, lift=14)
    for px in (cx + 70, cx + cal_w - 70):  # hung from two pins
        _pin(img, px, top + 76, (200, 30, 40))
    lx = cx + cal_w / 2 - 160
    _drop(img, _label("Advent", f"{data.date}  ·  one door a day", 320), lx, top - 8, 1.0, lift=6)
    _pin(img, lx + 16, top + 6, (214, 176, 60))
    _holly(img, lx + 300, top + 4)
    _snowfall(img, W, h)
    return _png(img, h)
