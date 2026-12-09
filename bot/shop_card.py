"""
The picture of /shop: a display case. Dark velvet behind glass in a walnut frame, glass shelves with a sample of
every item of one kind (card materials, card effects or slot skins) standing on them, four to a shelf, and a paper
price tag hanging under each one on a thread. What the player owns or wears is written on its tag.

Knows nothing about Discord or the database: bot/commands/shop.py fills ShopCard.
"""

import io
import math
import random
from dataclasses import dataclass
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

from . import gif, terminal as t
from .profile_card import SCALE as S, _font
from .quest_card import FADED, INK, NOTE, P, _frame, _paper
from .slots_gif import render_skin_preview
from .vip_card import MATERIALS, _texture

W = 1000
EDGE = 26                       # the frame
VELVET = (22, 26, 48)
BRASS_LIGHT, BRASS_DARK = (238, 206, 132), (150, 110, 46)
CREAM = (236, 226, 204)
GREEN_INK, RED_INK = (34, 112, 64), (170, 36, 40)
SWATCH = {"material": (196, 123), "effect": (196, 123), "skin": (170, 185)}
PER_SHELF = 4
FRAMES, FRAME_MS = 18, 90  # the effects case moves: each sample plays its effect in a loop
TAG_W, TAG_H = 196, 76
SHELF_TITLES = {"material": ("CARD MATERIALS", "what your /profile card is made of"),
                "effect": ("CARD EFFECTS", "they move over your /profile card"),
                "skin": ("SLOT SKINS", "your /slots machine: same odds, new pictures")}


@dataclass
class ShelfItem:
    id: str
    name: str
    price: int
    state: str = "sale"         # sale, owned or wearing
    winter: bool = False


@dataclass
class ShopCard:
    balance: int
    kind: str                   # material, effect or skin: the case shows one kind
    items: list                 # [ShelfItem], in the order they stand
    winter_until: str = "Jan 7"
    winter: bool = True         # snow on the frame


# ---------- the case ----------

def _drop(img: Image.Image, piece: Image.Image, x: float, y: float, angle: float, lift: float = 6):
    """Like quest_card._drop, but the shadow is blurred only around the piece: the case has dozens of pieces."""
    if angle:
        piece = piece.rotate(angle, expand=True, resample=Image.BICUBIC)
    blur = lift * 0.7 * S
    margin = int(blur * 3 + lift * S)
    shadow = Image.new("RGBA", (piece.width + 2 * margin, piece.height + 2 * margin))
    shadow.paste((10, 8, 20, 130), (margin, margin), piece.getchannel("A"))
    shadow = shadow.filter(ImageFilter.GaussianBlur(blur))
    img.alpha_composite(shadow, (int((x + 4) * S) - margin, int((y + lift * 0.8) * S) - margin))
    img.alpha_composite(piece, (int(x * S), int(y * S)))

def _velvet(w: int, h: int) -> Image.Image:
    img = Image.new("RGBA", (w * S, h * S), VELVET + (255,))
    pile = Image.effect_noise(img.size, 40).point(lambda v: abs(v - 128) // 4)
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", img.size, 0)] * 3 + [pile]))
    light = Image.new("RGBA", img.size)  # a lamp in the top of the case
    ImageDraw.Draw(light).ellipse(P(w * 0.1, -h * 0.35, w * 0.9, h * 0.55), fill=(90, 100, 150, 70))
    img.alpha_composite(light.filter(ImageFilter.GaussianBlur(90 * S)))
    return img


def _gradient(w: float, h: float, top, bottom) -> Image.Image:
    column = Image.new("RGBA", (1, int(h * S)))
    for y in range(column.height):
        k = y / max(1, column.height - 1)
        column.putpixel((0, y), tuple(int(a + (b - a) * k) for a, b in zip(top, bottom)) + (255,))
    return column.resize((int(w * S), int(h * S)))


def _brass_plate(text: str, size: int, pad: float = 26) -> Image.Image:
    font = _font(size, "ExtraBold")
    spaced = " ".join(text)
    w, h = font.getlength(spaced) / S + 2 * pad + 30, size + 26
    plate = Image.new("RGBA", (int(w * S), int(h * S)))
    mask = Image.new("L", plate.size)
    ImageDraw.Draw(mask).rounded_rectangle(P(0, 0, w, h), radius=5 * S, fill=255)
    plate.paste(_gradient(w, h, BRASS_LIGHT, BRASS_DARK), (0, 0), mask)
    d = ImageDraw.Draw(plate)
    d.rounded_rectangle(P(3, 3, w - 3, h - 3), radius=4 * S, outline=(255, 236, 180, 160), width=S)
    for x in (12, w - 12):  # screws
        d.ellipse(P(x - 4, h / 2 - 4, x + 4, h / 2 + 4), fill=(120, 86, 34, 255))
        d.line(P(x - 3, h / 2 - 1, x + 3, h / 2 + 1), fill=(236, 204, 130, 255), width=S)
    d.text(P(w / 2, h / 2 + 1.5), spaced, font=font, fill=(255, 240, 200, 200), anchor="mm")  # engraved edge
    d.text(P(w / 2, h / 2), spaced, font=font, fill=(84, 56, 18, 255), anchor="mm")
    return plate


def _shelf(img: Image.Image, x0: float, x1: float, y: float):
    """A glass shelf seen from a little above: a pale top, a bright front edge, a shadow on the velvet."""
    top = int((y - 20) * S)
    shadow = Image.new("RGBA", (img.width, 70 * S))
    ImageDraw.Draw(shadow).rectangle(P(x0 + 4, 28, x1 - 4, 42), fill=(0, 0, 0, 120))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(7 * S)), (0, top))
    d = ImageDraw.Draw(img)
    d.rectangle(P(x0, y - 7, x1, y), fill=(190, 214, 240, 46))
    d.rectangle(P(x0, y, x1, y + 5), fill=(200, 226, 250, 120))
    d.line(P(x0, y, x1, y), fill=(240, 250, 255, 220), width=S)


def _glass(img: Image.Image, w: int, h: int):
    """A soft reflection across the front glass."""
    layer = Image.new("RGBA", img.size)
    d = ImageDraw.Draw(layer)
    x, wide = w * 0.3, 120
    d.polygon(P(x, EDGE, x + wide, EDGE, x + wide - 260, h - EDGE, x - 260, h - EDGE), fill=(255, 255, 255, 7))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(30 * S)))


# ---------- samples ----------

def _rounded(piece: Image.Image, radius: float) -> Image.Image:
    mask = Image.new("L", piece.size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, piece.width - 1, piece.height - 1), radius=int(radius * S),
                                           fill=255)
    piece.putalpha(mask)
    return piece


def _mini_card(material: str, w: float, h: float) -> Image.Image:
    """A small card in the material: its texture, its border line, a chip. Sizes follow the card's width."""
    k = w / 104
    piece = _texture(material).resize((int(w * S), int(h * S)), Image.LANCZOS).convert("RGBA")
    look = MATERIALS[material]
    d = ImageDraw.Draw(piece)
    d.rounded_rectangle(P(4 * k, 4 * k, w - 4 * k, h - 4 * k), radius=int(4 * k * S), outline=look.line + (200,),
                        width=int(k * S))
    d.rounded_rectangle(P(w - 26 * k, h / 2 - 8 * k, w - 12 * k, h / 2 + 3 * k), radius=int(2 * k * S),
                        fill=(222, 186, 104, 255))
    d.text(P(10 * k, 17 * k), "BANKROLL", font=_font(int(6 * k), "ExtraBold"), fill=look.brand + (255,), anchor="ls")
    d.line(P(10 * k, h - 14 * k, w * 0.55, h - 14 * k), fill=look.muted + (160,), width=int(k * S))
    return _rounded(piece, 6 * k)


def _effect(effect: str, piece: Image.Image, w: float, f: int = 0):
    """
    Frame f of the effect on a small black card, painted at the card's size so the particles stay visible.
    Every particle moves a whole number of laps per loop, so the loop of FRAMES has no seam.
    """
    k = w / 104
    w, h = 104, 65  # painted in a small card's units, scaled by k
    d = ImageDraw.Draw(piece)
    rng = random.Random(effect)
    turn = 2 * math.pi * f / FRAMES

    def P(*values):  # noqa: N802 (the module's P, at this card's scale)
        return [int(round(v * k * S)) for v in values]

    def falling(n, laps=1, up=False):
        """(x, y, phase) of n things falling (or rising) through the card, laps times per loop."""
        out = []
        for _ in range(n):
            x, y0, phase = rng.uniform(4, w - 4), rng.uniform(0, h + 10), rng.uniform(0, 2 * math.pi)
            y = (y0 + laps * (h + 10) * f / FRAMES) % (h + 10) - 5
            out.append((x + 2 * math.sin(phase + turn), h - y if up else y, phase))
        return out

    if effect in ("snowfall", "golden_snow"):
        color = (255, 255, 255) if effect == "snowfall" else (255, 214, 110)
        for x, y, phase in falling(24):
            r = 0.9 + 0.9 * (phase / (2 * math.pi))
            d.ellipse(P(x - r, y - r, x + r, y + r), fill=color + (235,))
    elif effect == "embers":
        glow = Image.new("RGBA", piece.size)
        gd = ImageDraw.Draw(glow)
        for x, y, _ in falling(16, up=True):
            gd.ellipse(P(x - 4, y - 4, x + 4, y + 4), fill=(255, 120, 30, 120))
            d.ellipse(P(x - 1.3, y - 1.3, x + 1.3, y + 1.3), fill=(255, 190, 80, 255))
        piece.alpha_composite(glow.filter(ImageFilter.GaussianBlur(3 * k * S)))
    elif effect == "gold_sparkle":
        for _ in range(9):
            x, y, phase = rng.uniform(8, w - 8), rng.uniform(8, h - 8), rng.uniform(0, 2 * math.pi)
            size = 6 * max(0.0, math.sin(phase + turn))
            if size < 0.8:
                continue
            d.polygon(P(x, y - size, x + size / 4, y - size / 4, x + size, y, x + size / 4, y + size / 4, x, y + size,
                        x - size / 4, y + size / 4, x - size, y, x - size / 4, y - size / 4), fill=(255, 232, 150, 255))
    elif effect == "confetti":
        colors = [(240, 70, 80), (250, 200, 60), (70, 200, 120), (80, 150, 250), (200, 110, 240)]
        for i, (x, y, phase) in enumerate(falling(20)):
            a = phase + 2 * turn
            dx, dy = 2.6 * math.cos(a), 2.6 * math.sin(a)
            d.line(P(x - dx, y - dy, x + dx, y + dy), fill=colors[i % 5] + (255,), width=int(2 * k * S))
    elif effect == "money_rain":
        for x, y, phase in falling(9):
            wide = 0.8 + 3.2 * abs(math.cos(phase + turn))  # coins turn as they fall
            d.ellipse(P(x - wide, y - 4, x + wide, y + 4), fill=(214, 164, 40, 255), outline=(255, 226, 120, 255))
    elif effect == "northern_lights":
        glow = Image.new("RGBA", piece.size)
        gd = ImageDraw.Draw(glow)
        for i, (color, base) in enumerate((((40, 190, 110), 14), ((120, 70, 200), 24), ((30, 170, 150), 8))):
            pts = [(x, base + 6 * math.sin(x / 16 + i * 1.7 + turn)) for x in range(0, w + 4, 2)]
            gd.polygon(P(*[v for p in pts + [(x, y + 14) for x, y in reversed(pts)] for v in p]), fill=color + (150,))
        piece.alpha_composite(glow.filter(ImageFilter.GaussianBlur(4 * k * S)))


@lru_cache(maxsize=1)
def _blank_card() -> Image.Image:
    return _mini_card("black_steel", *SWATCH["effect"])


def _effect_card(effect: str, f: int) -> Image.Image:
    w, h = SWATCH["effect"]
    piece = _blank_card().copy()
    _effect(effect, piece, w, f)
    return _rounded(piece, 6 * w / 104)


@lru_cache(maxsize=32)
def _sample(kind: str, item: str) -> Image.Image:
    w, h = SWATCH[kind]
    if kind == "material":
        return _mini_card(item, w, h)
    if kind == "effect":
        return _effect_card(item, 0)
    machine = Image.open(io.BytesIO(render_skin_preview(item))).convert("RGBA")
    return machine.resize((int(w * S), int(h * S)), Image.LANCZOS)


# ---------- tags ----------

def _snowflake(d, x: float, y: float, r: float, color):
    for k in range(3):
        a = k * math.pi / 3
        d.line(P(x - r * math.cos(a), y - r * math.sin(a), x + r * math.cos(a), y + r * math.sin(a)),
               fill=color + (255,), width=S)


def _tag(item: ShelfItem, w: float = TAG_W, h: float = TAG_H) -> Image.Image:
    tag = _paper(w, h, NOTE)
    cut = Image.new("L", tag.size, 255)  # clipped top corners, like a luggage tag
    ImageDraw.Draw(cut).polygon(P(0, 0, 14, 0, 0, 14), fill=0)
    ImageDraw.Draw(cut).polygon(P(w, 0, w - 14, 0, w, 14), fill=0)
    tag.putalpha(cut)
    d = ImageDraw.Draw(tag)
    d.ellipse(P(w / 2 - 4, 7, w / 2 + 4, 15), fill=(60, 44, 30, 255))
    name_size = 21
    while _font(name_size, "ExtraBold").getlength(item.name) / S > w - 20:
        name_size -= 1
    d.text(P(w / 2, 42), item.name, font=_font(name_size, "ExtraBold"), fill=INK + (255,), anchor="ms")
    if item.state == "wearing":
        t.text(d, (w / 2, 64), "WEARING", 17, GREEN_INK, bold=True, anchor="ms")
    elif item.state == "owned":
        t.text(d, (w / 2, 64), "OWNED", 17, FADED, bold=True, anchor="ms")
    elif item.price:
        t.text(d, (w / 2, 64), f"{item.price:,} coins", 17, RED_INK, bold=True, anchor="ms")
    if item.winter:
        _snowflake(d, w - 16, h - 15, 6, (70, 130, 190))
    return tag


# ---------- the picture ----------

@lru_cache(maxsize=8)
def _case(h: int) -> Image.Image:
    """The velvet with the glass's reflection: the same for every player, so drawn once per height."""
    img = _velvet(W, h)
    _glass(img, W, h)
    return img


@lru_cache(maxsize=8)
def _frame_layer(h: int, winter: bool) -> Image.Image:
    layer = Image.new("RGBA", (W * S, h * S))
    _frame(layer, W, h, winter, EDGE)
    return layer


def _row_height(kind: str) -> int:
    return SWATCH[kind][1] + 26 + TAG_H + 38


def render_shop(data: ShopCard) -> tuple[bytes, str]:
    """The case as (bytes, "png"), or (bytes, "gif") for the effects, whose samples move."""
    rows = [data.items[i:i + PER_SHELF] for i in range(0, len(data.items), PER_SHELF)] or [[]]
    top = 176
    h = top + len(rows) * _row_height(data.kind) + 30
    img = _case(h).copy()
    rng = random.Random(5)

    plate = _brass_plate("BANKROLL SHOP", 24)
    _drop(img, plate, (W - plate.width / S) / 2, 48, 0, lift=6)
    d = ImageDraw.Draw(img)
    t.text(d, (EDGE + 30, 70), "buy once,", 17, CREAM)
    t.text(d, (EDGE + 30, 94), "keep forever", 17, CREAM)
    coins = _paper(206, 76, NOTE)
    cd = ImageDraw.Draw(coins)
    t.text(cd, (16, 27), "YOUR COINS", 14, FADED, bold=True)
    cd.text(P(16, 62), f"{data.balance:,}", font=_font(30, "ExtraBold"), fill=INK + (255,), anchor="ls")
    _drop(img, coins, W - EDGE - 30 - 206, 40, 2, lift=6)
    d = ImageDraw.Draw(img)
    title, note = SHELF_TITLES[data.kind]
    t.text(d, (W / 2, 140), title, 20, BRASS_LIGHT, bold=True, anchor="ms")
    t.text(d, (W / 2, 164), note, 15, (160, 166, 200), anchor="ms")
    if any(item.winter for item in data.items):
        _snowflake(d, EDGE + 37, 131, 6, (170, 200, 240))
        t.text(d, (EDGE + 50, 137), "winter items:", 15, (170, 200, 240))
        t.text(d, (EDGE + 50, 157), f"until {data.winter_until}", 15, (170, 200, 240))

    x0, x1 = EDGE + 22, W - EDGE - 22
    cell = (x1 - x0) / PER_SHELF
    sw, sh = SWATCH[data.kind]
    y = top
    placed = []  # (item id, x, y) of each sample, for the moving frames
    for row in rows:
        floor = y + 16 + sh + 4
        start = (x0 + x1) / 2 - cell * len(row) / 2
        for i, item in enumerate(row):
            cx = start + cell * (i + 0.5)
            _drop(img, _sample(data.kind, item.id), cx - sw / 2, floor - sh - 3, 0, lift=7)
            placed.append((item.id, cx - sw / 2, floor - sh - 3))
        _shelf(img, x0, x1, floor)
        d = ImageDraw.Draw(img)
        for i, item in enumerate(row):
            cx = start + cell * (i + 0.5)
            d.line(P(cx, floor + 5, cx, floor + 24), fill=(220, 210, 190, 200), width=S)
            _drop(img, _tag(item), cx - TAG_W / 2, floor + 20, rng.uniform(-3, 3), lift=5)
            d = ImageDraw.Draw(img)
        y += _row_height(data.kind)

    img.alpha_composite(_frame_layer(h, data.winter))
    final = img.resize((W, h), Image.LANCZOS).convert("RGB")
    if data.kind == "effect" and placed:
        return _moving(final, placed), "gif"
    out = io.BytesIO()
    final.save(out, format="PNG")
    return out.getvalue(), "png"


def _moving(still: Image.Image, placed: list) -> bytes:
    """The effects case as an endless GIF: only the samples change from frame to frame."""
    sw, sh = SWATCH["effect"]
    frames = []
    for f in range(FRAMES):
        frame = still.copy()
        for effect, x, y in placed:
            card = _effect_card(effect, f).resize((sw, sh), Image.LANCZOS)
            frame.paste(card.convert("RGB"), (int(round(x)), int(round(y))), card)
        frames.append(frame)
    samples = Image.new("RGB", (sw * len(placed), sh * 3))
    for i, (_, x, y) in enumerate(placed):
        for row, f in enumerate((0, FRAMES // 3, 2 * FRAMES // 3)):
            samples.paste(frames[f].crop((int(round(x)), int(round(y)), int(round(x)) + sw, int(round(y)) + sh)),
                          (i * sw, row * sh))
    # the inks are few pixels each: without their exact colours the prices would turn brown
    inks = [RED_INK, GREEN_INK, INK, FADED, NOTE, BRASS_LIGHT, BRASS_DARK, CREAM, (84, 56, 18)]
    swatches = Image.new("RGB", (len(inks), 1))
    for i, ink in enumerate(inks):
        swatches.putpixel((i, 0), ink)
    shared = gif.palette([(still, 110), (swatches, len(inks)), (samples, 255 - 110 - len(inks))])
    aurora = next(((int(round(x)), int(round(y)), int(round(x)) + sw, int(round(y)) + sh)
                   for effect, x, y in placed if effect == "northern_lights"), None)  # soft light: dithered
    return gif.encode(frames, [FRAME_MS] * FRAMES, shared, loop=True, dithered=aurora)
