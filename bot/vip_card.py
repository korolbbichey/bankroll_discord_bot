"""
The /profile card as a VIP member card: a bank card in a material the player picks (brushed steel, gold, marble,
carbon, hologram, ...) with the player's name embossed on it, their stats and their badges. With an effect on
(snow, sparks, coins, northern lights, ...) the card is an endless GIF; without one it's a PNG.

Materials and effects come from /shop (bot/cosmetics.py has the catalog). Knows nothing about Discord or the
database. Drawn at SCALE times the final size and shrunk at the end, like the other cards.
"""

import io
import math
import random
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import gif
from .profile_card import (BADGE_ICONS, MEDAL_PAD, SCALE as S, CardData, _avatar_circle, _fit_name, _font, _medal,
                           clean_name)

W, H = 1000, 600
PAD = 52
EFFECT_FRAMES, EFFECT_MS = 18, 80
AURORA_BOX = (0, 0, W, 230)  # where the northern lights move


# ---------- materials ----------

def _noise_streaks(w: int, h: int, strength: int, across: bool = False) -> Image.Image:
    """Fine brushed lines: L channel, 128 = none."""
    if across:
        return Image.effect_noise((w, 10), 60).resize((w, h), Image.BICUBIC)
    streaks = Image.effect_noise((10, h), 60).resize((w, h), Image.BICUBIC)
    fine = Image.effect_noise((max(1, w // 8), h), 40).resize((w, h), Image.BICUBIC)
    return Image.blend(streaks, fine, 0.5).point(lambda v: 128 + (v - 128) * strength // 10)


def _tint(base, streaks: Image.Image, light, dark) -> Image.Image:
    """A metal: the base colour, lighter or darker along the brushed lines."""
    w, h = streaks.size
    img = Image.new("RGBA", (w, h), base + (255,))
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", (w, h), c) for c in light]
                                    + [streaks.point(lambda v: max(0, v - 128) * 2 // 3)]))
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", (w, h), c) for c in dark]
                                    + [streaks.point(lambda v: max(0, 128 - v) * 2 // 3)]))
    return img


def _sheen(img: Image.Image, strength: int = 60):
    """A soft band of light across the card, as on a real metal card."""
    w, h = img.size
    band = Image.new("L", img.size, 0)
    ImageDraw.Draw(band).polygon([(w * 0.30, 0), (w * 0.52, 0), (w * 0.36, h), (w * 0.14, h)], fill=strength)
    light = Image.new("RGBA", img.size, (255, 255, 255, 0))
    light.putalpha(band.filter(ImageFilter.GaussianBlur(70 * S)))
    img.alpha_composite(light)


def _metal(base, light, dark):
    def make(w, h):
        img = _tint(base, _noise_streaks(w, h, 10), light, dark)
        _sheen(img)
        return img
    return make


def _marble(w: int, h: int) -> Image.Image:
    img = Image.new("RGBA", (w, h), (236, 232, 222, 255))
    cloud = Image.effect_noise((w // 40, h // 40), 30).resize((w, h), Image.BICUBIC)
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", (w, h), 200)] * 3 + [cloud.point(lambda v: abs(v - 128))]))
    veins = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(veins)
    rng = random.Random(4)
    for _ in range(7):  # veins wander across the stone
        x, y = rng.uniform(-0.1, 0.6) * w, rng.uniform(0, 1) * h
        angle = rng.uniform(-0.5, 0.3)
        points = []
        for _ in range(60):
            points.append((x, y))
            angle += rng.uniform(-0.25, 0.25)
            x += math.cos(angle) * 22 * S
            y += math.sin(angle) * 22 * S
        d.line(points, fill=rng.randint(50, 110), width=rng.choice((1, 1, 2)) * S)
    shade = Image.new("RGBA", (w, h), (120, 116, 110, 0))
    shade.putalpha(veins.filter(ImageFilter.GaussianBlur(1.6 * S)))
    img.alpha_composite(shade)
    return img


def _carbon(w: int, h: int) -> Image.Image:
    img = Image.new("RGBA", (w, h), (18, 18, 20, 255))
    d = ImageDraw.Draw(img)
    cell = 14 * S
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            up = ((x // cell) + (y // cell)) % 2
            top, low = ((58, 58, 62), (30, 30, 34)) if up else ((30, 30, 34), (48, 48, 52))
            for i in range(cell):  # each cell a small woven ridge, lit from above
                t = i / cell
                color = tuple(int(a + (b - a) * t) for a, b in zip(top, low))
                if up:
                    d.line((x, y + i, x + cell - 1, y + i), fill=color + (255,))
                else:
                    d.line((x + i, y, x + i, y + cell - 1), fill=color + (255,))
    _sheen(img, 40)
    return img


def _hologram(w: int, h: int) -> Image.Image:
    small = Image.new("RGB", (64, 40))
    px = small.load()
    for y in range(40):
        for x in range(64):
            hue = (x / 64 * 0.9 + y / 40 * 0.5) % 1.0
            r, g, b = [int(200 + 55 * math.sin(2 * math.pi * (hue + k / 3))) for k in range(3)]
            px[x, y] = (r, g, b)
    img = small.resize((w, h), Image.BICUBIC).convert("RGBA")
    sparkle = Image.effect_noise((w, h), 90).point(lambda v: 255 if v > 215 else 0)
    glitter = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    glitter.putalpha(sparkle.point(lambda v: v * 120 // 255))
    img.alpha_composite(glitter)
    return img


def _ice(w: int, h: int) -> Image.Image:
    img = Image.new("RGBA", (w, h), (78, 138, 196, 255))
    cloud = Image.effect_noise((w // 90, h // 90), 30).resize((w, h), Image.BICUBIC)
    frost = Image.new("RGBA", (w, h), (200, 226, 250, 0))
    frost.putalpha(cloud.point(lambda v: max(0, v - 118) * 3 // 2))
    img.alpha_composite(frost)
    cracks = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(cracks)
    rng = random.Random(9)
    for _ in range(14):  # thin cracks in the ice
        x, y = rng.uniform(0, w), rng.uniform(0, h)
        for _ in range(rng.randint(2, 5)):
            nx, ny = x + rng.uniform(-90, 90) * S, y + rng.uniform(-60, 60) * S
            d.line((x, y, nx, ny), fill=(236, 246, 255, 150), width=S)
            x, y = nx, ny
    img.alpha_composite(cracks)
    _sheen(img, 50)
    return img


def _christmas_eve(w: int, h: int) -> Image.Image:
    """Deep green velvet with a red ribbon across it: the advent's card."""
    img = _tint((20, 70, 44), _noise_streaks(w, h, 4, across=True), (60, 120, 80), (8, 30, 18))
    d = ImageDraw.Draw(img)
    # a ribbon tied across the top-left corner, like on a present
    a, b = 150 * S, 196 * S
    d.polygon([(0, a), (a, 0), (b, 0), (0, b)], fill=(150, 24, 34, 255))
    d.line([(0, a + 5 * S), (a + 5 * S, 0)], fill=(196, 60, 70, 255), width=2 * S)
    d.line([(0, b - 5 * S), (b - 5 * S, 0)], fill=(110, 14, 22, 255), width=2 * S)
    return img


@dataclass(frozen=True)
class Material:
    name: str
    make: Callable[[int, int], Image.Image]
    text: tuple            # the name and the numbers
    muted: tuple           # labels
    line: tuple            # borders, the XP bar, the avatar's ring
    brand: tuple           # BANKROLL at the top
    emboss: tuple | None = (0, 0, 0, 150)  # the name's pressed-in edge: dark on dark cards, light on light metal


GOLD_LINE = (214, 176, 96)
MATERIALS = {
    "black_steel": Material("Black Steel", _metal((34, 34, 38), (90, 90, 98), (10, 10, 12)), (244, 242, 236),
                            (170, 166, 158), GOLD_LINE, (226, 190, 110)),
    "gold_24k": Material("24K Gold", _metal((206, 164, 72), (255, 230, 150), (140, 100, 30)), (60, 40, 10),
                         (110, 80, 30), (120, 84, 24), (96, 64, 16), emboss=(255, 244, 200, 170)),
    "rose_gold": Material("Rose Gold", _metal((212, 150, 136), (255, 214, 200), (150, 92, 80)), (66, 30, 26),
                          (120, 70, 60), (130, 72, 62), (110, 56, 48), emboss=(255, 230, 222, 170)),
    "marble": Material("Carrara Marble", _marble, (44, 40, 36), (130, 120, 106), (176, 140, 70), (160, 124, 56),
                       emboss=None),
    "carbon": Material("Carbon", _carbon, (244, 242, 240), (170, 166, 166), (210, 44, 50), (220, 52, 56)),
    "hologram": Material("Hologram", _hologram, (36, 30, 70), (80, 70, 120), (60, 50, 110), (40, 32, 90),
                         emboss=None),
    "winter_ice": Material("Winter Ice", _ice, (250, 252, 255), (214, 232, 248), (236, 246, 255), (255, 255, 255)),
    "christmas_eve": Material("Christmas Eve", _christmas_eve, (250, 244, 228), (200, 214, 196), GOLD_LINE,
                              (232, 196, 116)),
}


@lru_cache(maxsize=16)
def _texture(material: str) -> Image.Image:
    return MATERIALS[material].make(W * S, H * S)


# ---------- effects: particles that move in a loop of EFFECT_FRAMES ----------

def _falling(rng, count, speed_range, size_range):
    """(x, y, size, speed, sway phase) for things that fall straight through the card once per loop."""
    return [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(*size_range), rng.choice(speed_range),
             rng.uniform(0, 2 * math.pi)) for _ in range(count)]


def _at(y: float, speed: int, f: int) -> float:
    """A position that moves `speed` heights per loop and wraps, so the loop has no seam."""
    return (y + speed * H * f / EFFECT_FRAMES) % (H + 40) - 20


def _fx_snow(color):
    def draw(d, f, rng):
        for x, y, r, speed, phase in _falling(rng, 70, (1, 1, 2), (1.2, 3.2)):
            fy = _at(y, speed, f)
            fx = x + 5 * math.sin(phase + 2 * math.pi * f / EFFECT_FRAMES)
            d.ellipse((fx - r, fy - r, fx + r, fy + r), fill=color)
    return draw


def _fx_embers(d, f, rng):
    for x, y, r, speed, phase in _falling(rng, 45, (1, 1), (1.2, 2.6)):
        fy = H - _at(H - y, speed, f)
        fx = x + 8 * math.sin(phase + 2 * math.pi * f / EFFECT_FRAMES)
        glow = (255, 150 + int(60 * math.sin(phase)), 40)
        d.ellipse((fx - r, fy - r, fx + r, fy + r), fill=glow)


def _fx_sparkle(d, f, rng):
    for _ in range(22):
        x, y, phase = rng.uniform(20, W - 20), rng.uniform(20, H - 20), rng.uniform(0, 2 * math.pi)
        size = 9 * max(0.0, math.sin(phase + 2 * math.pi * f / EFFECT_FRAMES))
        if size < 1:
            continue
        d.polygon([(x, y - size), (x + size * 0.25, y - size * 0.25), (x + size, y), (x + size * 0.25, y + size * 0.25),
                   (x, y + size), (x - size * 0.25, y + size * 0.25), (x - size, y), (x - size * 0.25, y - size * 0.25)],
                  fill=(255, 232, 150))


def _fx_confetti(d, f, rng):
    colors = [(240, 70, 80), (250, 200, 60), (70, 200, 120), (80, 150, 250), (200, 110, 240)]
    for x, y, size, speed, phase in _falling(rng, 55, (1, 1), (4, 7)):
        fy = _at(y, speed, f)
        turn = phase + 2 * math.pi * 2 * f / EFFECT_FRAMES
        wide = size * abs(math.cos(turn)) + 1
        fx = x + 10 * math.sin(phase + 2 * math.pi * f / EFFECT_FRAMES)
        d.rectangle((fx - wide, fy - size / 2, fx + wide, fy + size / 2), fill=colors[int(phase * 10) % len(colors)])


def _fx_money(d, f, rng):
    for x, y, size, speed, phase in _falling(rng, 24, (1, 1), (7, 11)):
        fy = _at(y, speed, f)
        wide = size * abs(math.cos(phase + 2 * math.pi * f / EFFECT_FRAMES)) + 1.5  # coins turn as they fall
        d.ellipse((x - wide, fy - size, x + wide, fy + size), fill=(214, 164, 40), outline=(255, 226, 120))


def _fx_aurora(frame: Image.Image, f: int) -> Image.Image:
    """Bands of green and violet light waving along the top of the card. Light adds to the card, like real light."""
    glow = Image.new("RGB", frame.size, (0, 0, 0))
    d = ImageDraw.Draw(glow)
    for i, (color, base_y) in enumerate((((40, 150, 90), 70), ((90, 50, 150), 120), ((30, 130, 120), 40))):
        points = []
        for x in range(0, W + 20, 20):
            wave = math.sin(x / 140 + 2 * math.pi * f / EFFECT_FRAMES + i * 1.7)
            points.append((x, base_y + 26 * wave))
        d.polygon(points + [(x, y + 60) for x, y in reversed(points)], fill=color)
    lit = ImageChops.add(frame.convert("RGB"), glow.filter(ImageFilter.GaussianBlur(16)))
    return lit.convert("RGBA")


EFFECTS = {
    "snowfall": ("Snowfall", _fx_snow((255, 255, 255))),
    "embers": ("Embers", _fx_embers),
    "gold_sparkle": ("Gold Sparkle", _fx_sparkle),
    "confetti": ("Confetti", _fx_confetti),
    "money_rain": ("Money Rain", _fx_money),
    "northern_lights": ("Northern Lights", None),
    "golden_snow": ("Golden Snow", _fx_snow((255, 214, 110))),
}


# ---------- the card ----------

def _poker_chip(level: int, color) -> Image.Image:
    """The level on a small poker chip at the avatar's corner."""
    size = 54 * S
    img = Image.new("RGBA", (size, size))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, size - 1, size - 1), fill=(250, 250, 250, 255))
    for i in range(8):  # the chip's edge spots
        a = i * math.pi / 4
        d.pieslice((0, 0, size - 1, size - 1), math.degrees(a) - 12, math.degrees(a) + 12, fill=color + (255,))
    d.ellipse((7 * S, 7 * S, size - 7 * S, size - 7 * S), fill=color + (255,))
    d.text((size / 2, size / 2), str(level), font=_font(18 if level < 100 else 14, "ExtraBold"), fill=(255, 255, 255),
           anchor="mm")
    return img


def _emv_chip() -> Image.Image:
    w, h = 70 * S, 52 * S
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=9 * S, fill=(226, 188, 104, 255), outline=(170, 128, 50, 255),
                        width=S)
    for y in (h * 0.33, h * 0.66):
        d.line((0, y, w * 0.32, y), fill=(160, 120, 46, 255), width=S)
        d.line((w * 0.68, y, w, y), fill=(160, 120, 46, 255), width=S)
    d.rounded_rectangle((w * 0.32, h * 0.2, w * 0.68, h * 0.8), radius=5 * S, outline=(160, 120, 46, 255), width=S)
    return img


def _text(d, xy, value, size, color, weight="Bold", anchor="ls"):
    """Text at final-pixel coordinates."""
    d.text((xy[0] * S, xy[1] * S), value, font=_font(size, weight), fill=color + (255,), anchor=anchor)


def _spaced(text: str) -> str:
    """Letters spread out, as printed on a card."""
    return " ".join(text)


def _still(data: CardData, avatar: bytes | None, material: str, member_since: str | None) -> Image.Image:
    m = MATERIALS[material]
    card = _texture(material).copy()
    over = Image.new("RGBA", card.size)
    d = ImageDraw.Draw(over)
    d.rounded_rectangle((18 * S, 18 * S, (W - 18) * S, (H - 18) * S), radius=20 * S, outline=m.line + (230,),
                        width=2 * S)
    _text(d, (PAD, 76), _spaced("BANKROLL"), 26, m.brand, "ExtraBold")
    _text(d, (PAD, 102), _spaced("VIP MEMBER CARD"), 12, m.muted, "Bold")

    # the rank, as a gold coin in the corner
    cx, cy, r = W - 82, 82, 40
    d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S), fill=(214, 172, 70, 255),
              outline=(250, 226, 150, 255), width=2 * S)
    _text(d, (cx, cy + 6), f"#{data.rank}" if data.rank else "—", 24 if (data.rank or 0) < 1000 else 17,
          (60, 40, 8), "ExtraBold", anchor="ms")
    _text(d, (cx, cy + 22), "RANK", 10, (90, 64, 18), "ExtraBold", anchor="ms")

    left = 214
    _text(d, (left, 170), _spaced(data.title.upper()), 14, m.line, "ExtraBold")
    name = clean_name(data.name)
    runs = _fit_name(name, 48, "ExtraBold", 560)
    x = left * S
    if m.emboss:
        shade = Image.new("RGBA", card.size)
        sd = ImageDraw.Draw(shade)
        sx = x
        light = sum(m.emboss[:3]) > 384  # a light edge sits close and sharp, a shadow falls softer
        for text, font in runs:
            sd.text((sx + (1 if light else 2) * S, (223.5 if light else 224) * S), text, font=font, fill=m.emboss,
                    anchor="ls")
            sx += font.getlength(text)
        over.alpha_composite(shade.filter(ImageFilter.GaussianBlur((0.6 if light else 2) * S)))
        d = ImageDraw.Draw(over)
    for text, font in runs:
        d.text((x, 222 * S), text, font=font, fill=m.text + (255,), anchor="ls")
        x += font.getlength(text)
    share = data.xp_into_level / data.level_span if data.level_span else 1.0
    d.line((left * S, 244 * S, 810 * S, 244 * S), fill=m.muted + (90,), width=2 * S)
    d.line((left * S, 244 * S, (left + (810 - left) * min(1.0, share)) * S, 244 * S), fill=m.line + (255,),
           width=3 * S)
    to_next = max(0, data.level_span - data.xp_into_level)
    _text(d, (left, 272), f"LEVEL {data.level}   ·   {data.xp_into_level:,} / {data.level_span:,} XP   ·   "
                          f"{to_next:,} TO LEVEL {data.level + 1}", 12, m.muted, "SemiBold")

    if member_since:
        _text(d, (W - 105, 236), "MEMBER", 11, m.muted, "ExtraBold", anchor="ms")
        _text(d, (W - 105, 254), f"SINCE {member_since}", 13, m.text, "ExtraBold", anchor="ms")

    for y in (292, 392):
        d.line((PAD * S, y * S, (W - PAD) * S, y * S), fill=m.line + (120,), width=S)
    stats = [(f"{data.balance:,}", "COINS"), (f"{data.games:,}", "GAMES"), (data.win_rate, "WIN RATE"),
             (f"+{data.best_win:,}", "BEST WIN"), (str(data.streak), "DAY STREAK")]
    col = (W - 2 * PAD) / len(stats)
    for i, (value, label) in enumerate(stats):
        cx = PAD + col * (i + 0.5)
        _text(d, (cx, 342), value, 30, m.text, "ExtraBold", anchor="ms")
        _text(d, (cx, 368), _spaced(label), 10, m.muted, "ExtraBold", anchor="ms")
        if i:
            x = PAD + col * i
            d.line((x * S, 312 * S, x * S, 374 * S), fill=m.line + (90,), width=S)

    earned = len(data.earned_badges & BADGE_ICONS.keys())
    _text(d, (PAD, 424), _spaced("BADGES"), 13, m.line, "ExtraBold")
    _text(d, (PAD + 118, 424), f"{earned} / {len(BADGE_ICONS)}", 13, m.text, "Bold")
    card.alpha_composite(over)

    # pictures over the drawing
    ring = Image.new("RGBA", (140 * S, 140 * S))
    ImageDraw.Draw(ring).ellipse((0, 0, ring.width - 1, ring.height - 1), fill=m.line + (255,))
    card.alpha_composite(ring, (44 * S, 136 * S))
    card.alpha_composite(_avatar_circle(avatar, clean_name(data.name), 128, data.accent), (50 * S, 142 * S))
    card.alpha_composite(_poker_chip(data.level, data.accent), (138 * S, 222 * S))
    card.alpha_composite(_emv_chip(), ((W - 140) * S, 150 * S))
    per_row = -(-len(BADGE_ICONS) // 2)
    size = min(56, int((W - 2 * PAD) / per_row) - 6)
    gap = (W - 2 * PAD - size * per_row) / (per_row - 1)
    for i, badge in enumerate(BADGE_ICONS):
        row, column = divmod(i, per_row)
        medal = _medal(badge, badge in data.earned_badges, size)
        x = PAD + column * (size + gap) - MEDAL_PAD
        y = 440 + row * (size + 14) - MEDAL_PAD
        card.alpha_composite(medal, (int(x * S), int(y * S)))
    return card.resize((W, H), Image.LANCZOS)


def _rounded(img: Image.Image) -> Image.Image:
    """Round the card's corners onto a dark background (GIF frames have no soft transparency)."""
    mask = Image.new("L", (W * 4, H * 4), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, W * 4 - 1, H * 4 - 1), radius=28 * 4, fill=255)
    back = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    back.paste(img, (0, 0), mask.resize((W, H), Image.LANCZOS))
    return back


def render_vip_card(data: CardData, avatar: bytes | None = None, material: str = "black_steel",
                    effect: str | None = None, member_since: str | None = None) -> tuple[bytes, str]:
    """The card as (bytes, "png") without an effect, or (bytes, "gif") with one."""
    still = _still(data, avatar, material if material in MATERIALS else "black_steel", member_since)
    if not effect or effect not in EFFECTS:
        out = io.BytesIO()
        _rounded(still).save(out, format="PNG", optimize=True)
        return out.getvalue(), "png"
    _, draw = EFFECTS[effect]
    frames = []
    for f in range(EFFECT_FRAMES):
        frame = still.copy()
        if draw is None:  # the northern lights are a soft light, not particles
            frame = _fx_aurora(frame, f)
        else:
            draw(ImageDraw.Draw(frame), f, random.Random(7))
        frames.append(frame.convert("RGB"))
    # the card, its medals (small, bright and easily washed out) and the moving parts each get their own colours
    aurora = draw is None
    band = AURORA_BOX[3] if aurora else H
    moving = Image.new("RGB", (W * 3, band))
    for i, f in enumerate((0, EFFECT_FRAMES // 3, 2 * EFFECT_FRAMES // 3)):
        moving.paste(frames[f].crop((0, 0, W, band)), (i * W, 0))
    shared = gif.palette([(still.crop((0, 0, W, 420)), 85 if aurora else 110), (still.crop((0, 420, W, H)), 70),
                          (moving, 100 if aurora else 75)])
    return gif.encode(frames, [EFFECT_MS] * EFFECT_FRAMES, shared, loop=True,
                      dithered=AURORA_BOX if aurora else None), "gif"
