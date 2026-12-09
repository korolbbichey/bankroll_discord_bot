"""
The picture of /quests: a cork board in a wooden frame with each quest pinned on it as a card. Progress is
punched holes (the cork shows through), a finished quest gets a DONE stamp, a Golden Quest is a card of gold foil.
A new player's starter quests are one printed checklist on the same board.
With winter=True the board is dressed for the New Year: snow on the frame, a string of lights, gift tags.
"""

import io
import math
import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFilter

from . import terminal as t
from .config import GOLDEN_QUEST_CHANCE
from .profile_card import SCALE as S, _font

W = 1000
INK, FADED = (40, 34, 30), (112, 100, 88)
CARD = (238, 228, 202)
NOTE = (250, 248, 240)
RED_INK = (186, 38, 38)
CORK_HOLE = (150, 108, 66)
TIERS = {"easy": ("EASY", 1, (46, 120, 70)), "medium": ("MEDIUM", 2, (176, 120, 20)), "hard": ("HARD", 3, (170, 44, 44))}
PINS = {"easy": (210, 40, 40), "medium": (230, 180, 40), "hard": (40, 120, 200)}
WINTER_TAGS = {"easy": (196, 36, 44), "medium": (32, 104, 60), "hard": CARD}
GOLD_PIN = (214, 176, 60)


@dataclass
class QuestView:
    tier: str        # easy, medium, hard or golden
    title: str
    progress: int
    goal: int
    reward: int
    done: bool
    streak: bool = False  # progress is wins in a row


@dataclass
class BoardData:
    day: str                         # "Wed, Dec 16"
    reset: str                       # "7h 12m"
    quests: list[QuestView] = field(default_factory=list)
    bonus: int = 150
    golden_chance: str = f"1 in {round(1 / GOLDEN_QUEST_CHANCE)}"
    winter: bool = False


@dataclass
class StarterData:
    steps: list[tuple[str, str, bool, int]]  # (title, command, done, reward)
    badge_reward: int
    winter: bool = False


def P(*values):
    return [int(round(v * S)) for v in values]


# ---------- the board ----------

def _cork(w: int, h: int) -> Image.Image:
    rng = random.Random(1)
    img = Image.new("RGBA", (w * S, h * S), (172, 128, 82, 255))
    noise = Image.effect_noise(img.size, 70).point(lambda v: abs(v - 128) // 3)
    dark = Image.new("RGBA", img.size, (92, 60, 34, 0))
    dark.putalpha(noise)
    img.alpha_composite(dark)
    d = ImageDraw.Draw(img)
    for _ in range(w * h // 150):  # cork granules
        x, y, r = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(0.6, 2.2)
        d.ellipse(P(x - r, y - r, x + r, y + r),
                  fill=rng.choice([(120, 82, 46, 110), (205, 165, 112, 100), (98, 66, 38, 90)]))
    for _ in range(14):  # old pin holes
        x, y = rng.uniform(40, w - 40), rng.uniform(40, h - 40)
        d.ellipse(P(x - 1.6, y - 1.6, x + 1.6, y + 1.6), fill=(60, 40, 24, 200))
    return img


def _frame(img: Image.Image, w: int, h: int, snow: bool, b: int = 26):
    """A walnut frame round the cork, with snow lying on it in winter."""
    wood = Image.new("RGBA", img.size, (74, 46, 28, 255))
    grain = Image.effect_noise((max(1, w * S // 40), h * S), 80).resize(img.size, Image.BICUBIC)
    streaks = Image.new("RGBA", img.size, (40, 24, 14, 0))
    streaks.putalpha(grain.point(lambda v: abs(v - 128)))
    wood.alpha_composite(streaks)
    mask = Image.new("L", img.size, 255)
    ImageDraw.Draw(mask).rectangle(P(b, b, w - b, h - b), fill=0)
    img.paste(wood, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rectangle(P(1, 1, w - 1, h - 1), outline=(30, 18, 10, 255), width=2 * S)
    d.line(P(3, 3, w - 3, 3), fill=(140, 96, 62, 255), width=2 * S)
    inner = Image.new("RGBA", img.size)  # the cork lies a little below the frame
    ImageDraw.Draw(inner).rectangle(P(b, b, w - b, b + 10), fill=(0, 0, 0, 90))
    ImageDraw.Draw(inner).rectangle(P(b, b, b + 8, h - b), fill=(0, 0, 0, 70))
    img.alpha_composite(inner.filter(ImageFilter.GaussianBlur(5 * S)))
    if snow:
        rng = random.Random(7)
        layer = Image.new("RGBA", img.size)
        sd = ImageDraw.Draw(layer)
        x = 0
        while x < w:
            r = rng.uniform(9, 18)
            sd.ellipse(P(x - r, -r * 0.5, x + r, r * 1.1), fill=(246, 249, 255, 255))
            x += r * 1.1
        for side in (0, w):
            sd.ellipse(P(side - 30, -14, side + 30, 40), fill=(246, 249, 255, 255))
        shadow = Image.new("RGBA", img.size)
        shadow.paste((90, 110, 140, 90), (0, 3 * S), layer.getchannel("A"))
        img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(3 * S)))
        img.alpha_composite(layer)


def _board(w: int, h: int, winter: bool) -> Image.Image:
    img = _cork(w, h)
    _frame(img, w, h, winter)
    if winter:
        _garland(img, w, 22, 16)
    return img


def _drop(img: Image.Image, piece: Image.Image, x: float, y: float, angle: float, lift: float = 10):
    """Lay a piece on the board at (x, y), turned a little, with its shadow. Returns its size."""
    piece = piece.rotate(angle, expand=True, resample=Image.BICUBIC)
    shadow = Image.new("RGBA", img.size)
    shadow.paste((20, 10, 0, 120), (int((x + 5) * S), int((y + lift * 0.8) * S)), piece.getchannel("A"))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(lift * 0.7 * S)))
    img.alpha_composite(piece, (int(x * S), int(y * S)))
    return piece.width / S, piece.height / S


def _pin(img: Image.Image, x: float, y: float, color):
    layer = Image.new("RGBA", img.size)
    ImageDraw.Draw(layer).ellipse(P(x - 5, y - 3, x + 13, y + 15), fill=(0, 0, 0, 110))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(3 * S)))
    d = ImageDraw.Draw(img)
    d.ellipse(P(x - 10, y - 10, x + 10, y + 10), fill=tuple(int(c * 0.6) for c in color) + (255,))
    d.ellipse(P(x - 9, y - 10, x + 8, y + 7), fill=color + (255,))
    d.ellipse(P(x - 5, y - 7, x - 1, y - 3), fill=(255, 255, 255, 170))


def _paper(w: float, h: float, color) -> Image.Image:
    piece = Image.new("RGBA", (int(w * S), int(h * S)), color + (255,))
    noise = Image.effect_noise(piece.size, 10).point(lambda v: abs(v - 128) // 3)
    piece.alpha_composite(Image.merge("RGBA", [Image.new("L", piece.size, 70)] * 3 + [noise]))
    return piece


def _wrap(text: str, size: int, max_w: float) -> list[str]:
    font = _font(size, "ExtraBold")
    lines, line = [], ""
    for word in text.split():
        test = f"{line} {word}".strip()
        if font.getlength(test) / S <= max_w or not line:
            line = test
        else:
            lines.append(line)
            line = word
    lines.append(line)
    return lines


def _diamonds(d, x: float, y: float, filled: int, color):
    for i in range(3):
        cx = x + i * 16
        poly = [(cx * S, (y - 6) * S), ((cx + 6) * S, y * S), (cx * S, (y + 6) * S), ((cx - 6) * S, y * S)]
        if i < filled:
            d.polygon(poly, fill=color + (255,))
        else:
            d.polygon(poly, outline=color + (255,), width=int(1.5 * S))


def _holes(piece: Image.Image, x: float, y: float, punched: int, total: int, spacing: float, faded=FADED):
    """Progress as punched holes: the punched ones show the cork through, the rest are printed circles."""
    d = ImageDraw.Draw(piece)
    for i in range(total):
        cx = x + i * spacing
        if i < punched:
            d.ellipse(P(cx - 8, y - 8, cx + 8, y + 8), fill=CORK_HOLE + (255,))
            d.arc(P(cx - 8, y - 8, cx + 8, y + 8), 200, 340, fill=(70, 46, 26, 255), width=2 * S)
        else:
            d.ellipse(P(cx - 8, y - 8, cx + 8, y + 8), outline=faded + (200,), width=int(1.4 * S))


def _stamp(word: str, color, size: int = 30, angle: float = -12) -> Image.Image:
    font = _font(size, "ExtraBold")
    tw, th = font.getlength(word) / S + 36, size + 26
    stamp = Image.new("RGBA", (int(tw * S), int(th * S)))
    sd = ImageDraw.Draw(stamp)
    sd.rounded_rectangle(P(3, 3, tw - 3, th - 3), radius=8 * S, outline=color + (255,), width=4 * S)
    sd.text((tw / 2 * S, th / 2 * S), word, font=font, fill=color + (255,), anchor="mm")
    grain = Image.effect_noise(stamp.size, 90).point(lambda v: 255 if v > 92 else 0)  # worn rubber
    stamp.putalpha(Image.composite(stamp.getchannel("A").point(lambda a: a * 210 // 255), Image.new("L", stamp.size, 0),
                                   grain))
    return stamp.rotate(angle, expand=True, resample=Image.BICUBIC)


def progress_text(quest: QuestView) -> str:
    shown = min(quest.progress, quest.goal)
    return f"{shown:,} / {quest.goal:,}" + (" in a row" if quest.streak else "")


# ---------- the pieces ----------

def _quest_card(quest: QuestView, winter: bool) -> Image.Image:
    w, h = 270, 318
    color = WINTER_TAGS[quest.tier] if winter else CARD
    light_ink = color != CARD
    piece = _paper(w, h, color)
    d = ImageDraw.Draw(piece)
    name, level, tint = TIERS[quest.tier]
    ink, faded = ((250, 244, 230), (232, 214, 196)) if light_ink else (INK, FADED)
    top = 40
    if winter:  # a gift tag: the top corners cut off, a hole for the string
        mask = Image.new("L", piece.size, 255)
        md = ImageDraw.Draw(mask)
        md.polygon(P(0, 0, 46, 0, 0, 46), fill=0)
        md.polygon(P(w, 0, w - 46, 0, w, 46), fill=0)
        md.ellipse(P(w / 2 - 9, 22, w / 2 + 9, 40), fill=0)
        piece.putalpha(mask)
        d.ellipse(P(w / 2 - 14, 17, w / 2 + 14, 45), outline=(214, 190, 120, 255), width=3 * S)
        top = 66
    t.text(d, (28, top), name, 15, ink if light_ink else tint, bold=True)
    _diamonds(d, w - 60, top - 5, level, ink if light_ink else tint)
    d.line(P(28, top + 14, w - 28, top + 14), fill=faded + (160,), width=S)
    y = top + 52
    for line in _wrap(quest.title, 25, w - 56)[:3]:
        d.text((28 * S, y * S), line, font=_font(25, "ExtraBold"), fill=ink + (255,), anchor="ls")
        y += 31
    steps = quest.goal if quest.goal <= 10 else 10  # one hole a step, or ten for a sum
    punched = min(steps, quest.progress if quest.goal <= 10 else 10 * quest.progress // quest.goal)
    if quest.done:
        punched = steps
    spacing = min(23, (w - 72) / max(1, steps - 1))
    hy = h - 108
    _holes(piece, 36, hy, punched, steps, spacing, faded)
    t.text(d, (28, hy + 34), progress_text(quest), 15, faded)
    reward = f"+{quest.reward:,}"
    t.text(d, (28, h - 30), reward, 30, ink, bold=True)
    t.text(d, (28 + t.width(reward, 30, True) + 8, h - 31), "coins", 15, faded)
    if quest.done:  # on the empty paper right of the reward
        stamp = _stamp("DONE", (255, 255, 255) if light_ink else RED_INK)
        piece.alpha_composite(stamp, (int((w - 18) * S - stamp.width), int((h - 18) * S - stamp.height)))
    return piece


def _foil(w: int, h: int) -> Image.Image:
    base = Image.new("RGBA", (w * S, h * S), (206, 164, 62, 255))
    streaks = Image.effect_noise((w * S, 12), 60).resize(base.size, Image.BICUBIC)
    for color, curve in (((255, 236, 160), lambda v: max(0, v - 128) // 2), ((120, 84, 20), lambda v: max(0, 128 - v) // 2)):
        layer = Image.new("RGBA", base.size, color + (0,))
        layer.putalpha(streaks.point(curve))
        base.alpha_composite(layer)
    band = Image.new("L", base.size, 0)  # one soft band of light across the foil
    ImageDraw.Draw(band).polygon(P(w * 0.18, 0, w * 0.42, 0, w * 0.27, h, w * 0.03, h), fill=70)
    shine = Image.new("RGBA", base.size, (255, 248, 210, 0))
    shine.putalpha(band.filter(ImageFilter.GaussianBlur(30 * S)))
    base.alpha_composite(shine)
    return base


def _star(cx: float, cy: float, r_out: float, r_in: float) -> list[tuple[float, float]]:
    return [((cx + (r_out if i % 2 == 0 else r_in) * math.cos(-math.pi / 2 + i * math.pi / 5)) * S,
             (cy + (r_out if i % 2 == 0 else r_in) * math.sin(-math.pi / 2 + i * math.pi / 5)) * S) for i in range(10)]


def _golden_card(quest: QuestView, reset: str, chance: str, winter: bool) -> Image.Image:
    w, h = 600, 230
    piece = _foil(w, h)
    d = ImageDraw.Draw(piece)
    engraved = (74, 48, 6)
    d.rectangle(P(10, 10, w - 10, h - 10), outline=(250, 226, 150, 255), width=2 * S)
    d.rectangle(P(16, 16, w - 16, h - 16), outline=(140, 100, 30, 255), width=S)
    sx, sy = 104, h / 2  # an embossed star: light up and left, shade down and right
    d.polygon(_star(sx + 2.5, sy + 2.5, 62, 26), fill=(130, 92, 24, 255))
    d.polygon(_star(sx - 2, sy - 2, 62, 26), fill=(255, 238, 176, 255))
    d.polygon(_star(sx, sy, 60, 25), fill=(214, 172, 70, 255))
    x0 = 226
    t.text(d, (x0, 52), "GOLDEN QUEST", 17, engraved, bold=True)
    t.text(d, (w - 34, 52), chance, 13, engraved, anchor="rs")
    y = 92
    for line in _wrap(quest.title, 27, w - x0 - 34)[:2]:
        d.text((x0 * S, y * S), line, font=_font(27, "ExtraBold"), fill=engraved + (255,), anchor="ls")
        y += 32
    line = progress_text(quest) if quest.done else f"{progress_text(quest)}  ·  ends in {reset}"  # the stamp says done
    t.text(d, (x0, h - 64), line, 14, engraved)
    reward = f"+{quest.reward:,}"
    t.text(d, (x0, h - 32), reward, 30, engraved, bold=True)
    t.text(d, (x0 + t.width(reward, 30, True) + 12, h - 33), "& Golden Ticket badge", 15, engraved)
    if winter:  # wrapped like a present
        d.rectangle(P(180, 0, 206, h), fill=(176, 24, 36, 255))
        d.line(P(183, 0, 183, h), fill=(220, 70, 80, 255), width=2 * S)
    if quest.done:
        stamp = _stamp("DONE", (150, 30, 30), size=34)  # over the star: the right side is all text
        piece.alpha_composite(stamp, (int(sx * S - stamp.width / 2), int(sy * S - stamp.height / 2)))
    return piece


def _bow(img: Image.Image, x: float, y: float):
    layer = Image.new("RGBA", img.size)
    d = ImageDraw.Draw(layer)
    rib, dark = (190, 28, 40, 255), (120, 14, 24, 255)
    d.polygon(P(x, y, x - 46, y - 26, x - 50, y + 18), fill=rib)
    d.polygon(P(x, y, x + 46, y - 26, x + 50, y + 18), fill=rib)
    d.polygon(P(x - 4, y + 6, x - 22, y + 50, x - 8, y + 44), fill=dark)
    d.polygon(P(x + 4, y + 6, x + 22, y + 50, x + 8, y + 44), fill=dark)
    d.ellipse(P(x - 11, y - 11, x + 11, y + 11), fill=(210, 40, 52, 255))
    d.line(P(x - 40, y - 18, x - 10, y - 2), fill=(236, 96, 104, 255), width=2 * S)
    shadow = Image.new("RGBA", img.size)
    shadow.paste((0, 0, 0, 110), (4 * S, 6 * S), layer.getchannel("A"))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(4 * S)))
    img.alpha_composite(layer)


def _label(title: str, subtitle: str, w: int = 300) -> Image.Image:
    piece = _paper(w, 74, NOTE)
    d = ImageDraw.Draw(piece)
    d.text((22 * S, 40 * S), title, font=_font(26, "ExtraBold"), fill=INK + (255,), anchor="ls")
    t.text(d, (22, 62), subtitle, 13, FADED)
    return piece


def _bonus_tag(done: int, bonus: int, winter: bool) -> Image.Image:
    w, h = 250, 96
    piece = _paper(w, h, (196, 36, 44) if winter else NOTE)
    d = ImageDraw.Draw(piece)
    ink, faded = ((255, 250, 240), (250, 214, 210)) if winter else (INK, FADED)
    t.text(d, (22, 36), "ALL THREE", 15, ink, bold=True)
    t.text(d, (w - 22, 36), f"+{bonus:,}", 22, ink, bold=True, anchor="rs")
    _holes(piece, 30, 62, done, 3, 26, faded)
    t.text(d, (112, 67), "bonus paid!" if done == 3 else f"{done} of 3 done", 13, faded)
    return piece


def _garland(img: Image.Image, w: int, y0: float, sag: float):
    colors = [(255, 70, 60), (255, 200, 60), (80, 200, 110), (90, 150, 255)]
    pts = [(x, y0 + sag * math.sin(math.pi * ((x % (w / 2)) / (w / 2)))) for x in range(10, w - 9, 4)]
    glow = Image.new("RGBA", img.size)
    gd = ImageDraw.Draw(glow)
    d = ImageDraw.Draw(img)
    d.line([(x * S, y * S) for x, y in pts], fill=(30, 50, 30, 255), width=3 * S)
    bulbs = [(x, y, colors[i % 4]) for i, (x, y) in enumerate(pts[::9])]
    for x, y, c in bulbs:
        gd.ellipse(P(x - 22, y - 8, x + 22, y + 36), fill=c + (120,))
    img.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10 * S)))
    for x, y, c in bulbs:
        d.rectangle(P(x - 4, y - 2, x + 4, y + 6), fill=(60, 66, 60, 255))
        d.ellipse(P(x - 7, y + 4, x + 7, y + 24), fill=c + (255,))
        d.ellipse(P(x - 4, y + 7, x, y + 13), fill=(255, 255, 255, 190))


def _snowfall(img: Image.Image, w: int, h: int, n: int = 55):
    rng = random.Random(11)
    layer = Image.new("RGBA", img.size)
    d = ImageDraw.Draw(layer)
    for _ in range(n):
        x, y, r = rng.uniform(0, w), rng.uniform(0, h), rng.uniform(1.2, 3.6)
        d.ellipse(P(x - r, y - r, x + r, y + r), fill=(255, 255, 255, rng.randint(140, 230)))
    img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(0.6 * S)))


def _holly(img: Image.Image, x: float, y: float):
    d = ImageDraw.Draw(img)
    for dx in (-22, 22):
        cx = x + dx
        d.polygon(P(cx - 24, y, cx - 10, y - 10, cx, y - 6, cx + 10, y - 12, cx + 24, y, cx + 10, y + 10, cx, y + 6,
                    cx - 10, y + 12), fill=(30, 110, 56, 255))
        d.line(P(cx - 20, y, cx + 20, y), fill=(70, 150, 90, 255), width=S)
    for bx, by in ((-6, 2), (6, 2), (0, -8)):
        d.ellipse(P(x + bx - 7, y + by - 7, x + bx + 7, y + by + 7), fill=(200, 24, 36, 255))
        d.ellipse(P(x + bx - 4, y + by - 5, x + bx - 1, y + by - 2), fill=(255, 200, 200, 220))


def _png(img: Image.Image, h: int) -> bytes:
    final = img.resize((W, h), Image.LANCZOS).convert("RGB")
    out = io.BytesIO()
    final.save(out, format="PNG", optimize=True)
    return out.getvalue()


# ---------- the pictures ----------

def render_board(data: BoardData) -> bytes:
    """The day's quests pinned on the board."""
    winter = data.winter
    regular = [quest for quest in data.quests if quest.tier != "golden"]
    golden = next((quest for quest in data.quests if quest.tier == "golden"), None)
    top = 78 if winter else 50
    cards_bottom = top + 110 + 340
    h = cards_bottom + (30 + 236 + 46 if golden else 40)
    img = _board(W, h, winter)
    _drop(img, _label("Winter quests" if winter else "Daily quests", f"{data.day}  ·  new ones in {data.reset}"),
          48, top, -1.2, lift=6)
    _pin(img, 64, top + 14, (200, 30, 40) if winter else (40, 120, 200))
    if winter:
        _holly(img, 318, top + 12)

    angles = {"easy": -1.6, "medium": 0.9, "hard": -0.7}
    for i, quest in enumerate(regular):
        x, y = 50 + i * 310, top + 110
        pw, _ = _drop(img, _quest_card(quest, winter), x, y, angles.get(quest.tier, 0))
        if winter:  # the tag hangs by a string from its pin
            cx = x + pw / 2
            ImageDraw.Draw(img).line(P(cx, y - 18, cx - 2, y + 32), fill=(200, 170, 110, 255), width=2 * S)
            _pin(img, cx, y - 20, GOLD_PIN)
        else:
            _pin(img, x + pw / 2, y + 16, PINS.get(quest.tier, (60, 60, 60)))

    done = sum(quest.done for quest in regular)
    if golden:
        gx, gy = 48, cards_bottom + 30
        # kept straight: on a card this wide any turn makes the lines of text look crooked
        gw, _ = _drop(img, _golden_card(golden, data.reset, data.golden_chance, winter), gx, gy, 0, lift=14)
        if winter:
            _bow(img, gx + 196, gy + 10)
        else:
            _pin(img, gx + gw / 2, gy + 14, GOLD_PIN)
        tx, ty = 700, cards_bottom + 96
    else:
        tx, ty = W - 300, top - (16 if winter else -2)
    _drop(img, _bonus_tag(done, data.bonus, winter), tx, ty, 1.4, lift=6)
    _pin(img, tx + 125, ty + 12, GOLD_PIN if winter else (60, 60, 60))
    if winter:
        _snowfall(img, W, h)
    return _png(img, h)


def render_starter(data: StarterData) -> bytes:
    """A new player's starter quests: one printed checklist pinned on the board."""
    winter = data.winter
    top = 78 if winter else 50
    rows = len(data.steps)
    sheet_h = 150 + rows * 58 + 92
    h = top + 30 + sheet_h + 50
    img = _board(W, h, winter)
    sw = 640
    sheet = _paper(sw, sheet_h, NOTE)
    d = ImageDraw.Draw(sheet)
    d.text((40 * S, 62 * S), "Getting started", font=_font(32, "ExtraBold"), fill=INK + (255,), anchor="ls")
    done = sum(step_done for _, _, step_done, _ in data.steps)
    t.text(d, (40, 92), f"a tour of the bot · {done} of {rows} done · any bet counts", 14, FADED)
    d.line(P(40, 112, sw - 40, 112), fill=FADED + (160,), width=S)
    y = 150
    for title, command, step_done, reward in data.steps:
        box = P(40, y - 20, 64, y + 4)
        d.rectangle(box, outline=INK + (255,), width=2 * S)
        if step_done:  # a pen tick, past the box like a real one
            d.line(P(43, y - 9, 51, y + 1, 70, y - 26), fill=RED_INK + (255,), width=4 * S, joint="curve")
        ink = FADED if step_done else INK
        d.text((84 * S, y * S), title, font=_font(22, "Bold"), fill=ink + (255,), anchor="ls")
        text = f"+{reward:,}"
        t.text(d, (sw - 40, y), text, 20, ink, bold=True, anchor="rs")
        start = 84 + _font(22, "Bold").getlength(title) / S + 10
        if command:  # where to do it, in the mono of a command
            t.text(d, (start + 2, y - 1), command, 15, FADED)
            title_end, start = start - 10, start + t.width(command, 15) + 14
        else:
            title_end = start - 10
        stop = sw - 40 - t.width(text, 20, True) - 10
        x = start
        while x <= stop:  # dot leaders
            d.ellipse(P(x - 0.9, y - 5.9, x + 0.9, y - 4.1), fill=FADED + (150,))
            x += 7
        if step_done:
            d.line(P(84, y - 8, title_end, y - 8), fill=FADED + (200,), width=2 * S)
        y += 58
    d.line(P(40, y - 18, sw - 40, y - 18), fill=FADED + (160,), width=S)
    t.text(d, (40, y + 18), "All five:", 16, INK, bold=True)
    t.text(d, (40 + t.width("All five:", 16, True) + 10, y + 18), f"Fresh Start badge  +{data.badge_reward:,}", 16, INK)
    t.text(d, (40, y + 44), "then three new quests every day", 13, FADED)
    x0 = (W - sw) / 2
    pw, _ = _drop(img, sheet, x0, top + 30, -0.8, lift=12)
    _pin(img, x0 + pw / 2, top + 46, (40, 120, 200) if not winter else (200, 30, 40))
    if winter:
        _snowfall(img, W, h)
    return _png(img, h)
