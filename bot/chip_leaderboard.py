"""
The /leaderboard as an animated GIF: the top 3 are towers of casino chips on green felt, built chip by chip while
their net worth counts up, the winner's last. Places 4-10 are printed rows under them, and the viewer's own place
comes last when they're outside the top 10. In winter, snow falls while the towers build.
The animation plays once and stays on the last frame. Knows nothing about Discord or the database.
"""

import io
import math
import random
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from .profile_card import FONT_FILE, SCALE as S, _avatar_circle, _fit_name, _font, _runs_width, clean_name



@dataclass
class LeaderboardEntry:
    rank: int
    name: str
    balance: int   # net worth: balance + crypto + stocks
    level: int
    avatar: bytes | None = None
    is_viewer: bool = False


W = 1000
GOLD_TEXT = (226, 196, 120)
TEXT, MUTED = (240, 238, 228), (170, 196, 176)
FELT, FELT_DARK = (34, 104, 66), (12, 46, 28)

# rank: (centre x, chip colours: body, stripes, edge)
TOWERS = {
    2: (250, (60, 96, 196), (236, 240, 250), (30, 50, 120)),
    1: (500, (214, 160, 40), (176, 30, 36), (130, 90, 14)),
    3: (750, (196, 104, 44), (250, 232, 210), (120, 56, 18)),
}
CHIP_W, CHIP_T = 96, 10          # a chip's width and thickness, in final pixels
TOWER_MAX, TOWER_MIN = 250, 40   # tower heights for #1 and the least a tower gets
HEADER, TOWERS_H, ROW_H = 132, 500, 50
BUILD_FRAMES, FRAME_MS, HOLD_MS = 22, 60, 60_000
CLEAR = 255  # the see-through colour index of the GIF


def tower_heights(values: list[int]) -> list[int]:
    """
    Heights for the top 3, #1 first. Linear while #3 has at least a tenth of #1; past that a square root, so the
    other towers aren't a single chip next to a skyscraper.
    """
    top = max(values[0], 1)
    shape = (lambda share: share) if values[-1] >= top * 0.1 else math.sqrt
    return [max(TOWER_MIN, round(TOWER_MAX * shape(max(value, 0) / top))) for value in values]


# ---------- chips ----------

def _chip(body, stripe, edge, phase: float, width: int = CHIP_W) -> Image.Image:
    """One chip seen from the front and a little above: a band with the edge spots, and the top face."""
    k = 4  # drawn big, then shrunk for smooth edges
    w, t, face = width * k, CHIP_T * k * width // CHIP_W, width * k * 0.27
    img = Image.new("RGBA", (w + 2 * k, int(t + face + 2 * k)))
    d = ImageDraw.Draw(img)
    x0, x1, top = k, w + k, k
    d.ellipse((x0, top + t, x1, top + t + face), fill=edge + (255,))           # the bottom rim
    d.rectangle((x0, top + face / 2, x1, top + t + face / 2), fill=body + (255,))
    for i in range(8):  # edge spots, on the front half of the band only
        angle = phase + i * math.pi / 4
        if math.sin(angle) <= 0.4:
            continue
        cx = (x0 + x1) / 2 + (w / 2) * math.cos(angle)
        half = w * 0.05 * math.sin(angle)
        d.rectangle((cx - half, top + face / 2 + 1, cx + half, top + t + face / 2 - 1), fill=stripe + (255,))
    d.ellipse((x0, top, x1, top + face), fill=tuple(min(255, c + 26) for c in body) + (255,))  # the top face
    d.ellipse((x0 + w * 0.2, top + face * 0.2, x1 - w * 0.2, top + face * 0.8), outline=stripe + (220,),
              width=max(1, k * width // CHIP_W * 2))
    return img.resize((img.width // k, img.height // k), Image.LANCZOS)


def _chip_set(colors, width: int = CHIP_W) -> list[Image.Image]:
    """A few turns of the same chip, so a tower's spots don't line up."""
    return [_chip(*colors, phase=i * 0.37, width=width) for i in range(5)]


def _stack(img: Image.Image, chips: list[Image.Image], cx: float, base: float, count: int, seed: int,
           falling: float = 0):
    """Lay count chips from base upward; the top one still falling by `falling` pixels."""
    rng = random.Random(seed)
    for i in range(count):
        chip = chips[i % len(chips)]
        jitter = rng.uniform(-1.6, 1.6)
        y = base - (i + 1) * CHIP_T - chip.height + CHIP_T * 2.2
        if i == count - 1:
            y -= falling
        img.alpha_composite(chip, (int(cx - chip.width / 2 + jitter), int(y)))


# ---------- the still parts ----------

def _felt(h: int) -> Image.Image:
    """Green felt, lighter in the middle, with the fine noise of cloth."""
    img = Image.new("RGBA", (W * S, h * S), FELT_DARK + (255,))
    glow = Image.new("L", img.size, 0)
    ImageDraw.Draw(glow).ellipse((W * S * 0.08, -h * S * 0.1, W * S * 0.92, h * S * 0.75), fill=255)
    light = Image.new("RGBA", img.size, FELT + (255,))
    img = Image.composite(light, img, glow.filter(ImageFilter.GaussianBlur(160 * S)))
    noise = Image.effect_noise(img.size, 40).point(lambda v: abs(v - 128) // 6)
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", img.size, 0)] * 3 + [noise]))
    return img


def _name(d, name: str, x: float, y: float, size: int, max_w: int, anchor: str = "ms", weight: str = "ExtraBold"):
    runs = _fit_name(clean_name(name), size, weight, max_w)
    start = x * S - (_runs_width(runs) / 2 if anchor == "ms" else 0)
    for text, font in runs:
        d.text((start, y * S), text, font=font, fill=TEXT + (255,), anchor="ls")
        start += font.getlength(text)


def amount(value: int, signed: bool) -> str:
    return f"{value:+,}" if signed else f"{value:,}"


def _row(img: Image.Image, entry: LeaderboardEntry, top: float, mini: Image.Image, signed: bool):
    mid = top + ROW_H / 2
    if entry.is_viewer:  # on its own layer: drawing straight onto the felt would replace it, not tint it
        layer = Image.new("RGBA", img.size)
        ImageDraw.Draw(layer).rounded_rectangle((40 * S, (top + 4) * S, (W - 40) * S, (top + ROW_H - 4) * S),
                                                radius=10 * S, fill=(255, 255, 255, 22), outline=GOLD_TEXT + (160,),
                                                width=S)
        img.alpha_composite(layer)
    d = ImageDraw.Draw(img)
    d.text((86 * S, (mid + 7) * S), f"#{entry.rank}", font=_font(18, "ExtraBold"), fill=GOLD_TEXT + (255,),
           anchor="rs")
    img.alpha_composite(_avatar_circle(entry.avatar, clean_name(entry.name), 32, (90, 140, 100)),
                        (104 * S, int((mid - 16) * S)))
    _name(d, entry.name, 150, mid + 7, 19, 420, anchor="ls", weight="Bold")
    d.text(((W - 290) * S, (mid + 6) * S), f"LV {entry.level}", font=_font(13, "SemiBold"), fill=MUTED + (255,),
           anchor="rs")
    d.text(((W - 98) * S, (mid + 7) * S), amount(entry.balance, signed), font=_font(20, "ExtraBold"), fill=TEXT + (255,),
           anchor="rs")
    img.alpha_composite(mini, (int((W - 84) * S), int(mid * S - mini.height / 2)))
    if not entry.is_viewer:
        dots = Image.new("RGBA", img.size)
        dd = ImageDraw.Draw(dots)
        for x in range(40, W - 40, 8):  # a dotted line under the row
            dd.ellipse(((x - 0.8) * S, (top + ROW_H - 1.8) * S, (x + 0.8) * S, (top + ROW_H - 0.2) * S),
                       fill=(255, 255, 255, 40))
        img.alpha_composite(dots)


def _base(entries, viewer, h: int, title: str, subtitle: str, signed: bool) -> Image.Image:
    img = _felt(h)
    d = ImageDraw.Draw(img)
    title = " ".join(title.upper())
    d.text((W / 2 * S, 66 * S), title, font=_font(34, "ExtraBold"), fill=GOLD_TEXT + (255,), anchor="ms")
    tw = _font(34, "ExtraBold").getlength(title) / S
    for x0, x1 in ((W / 2 - tw / 2 - 150, W / 2 - tw / 2 - 24), (W / 2 + tw / 2 + 24, W / 2 + tw / 2 + 150)):
        d.line((x0 * S, 54 * S, x1 * S, 54 * S), fill=GOLD_TEXT + (150,), width=S)
    d.text((W / 2 * S, 96 * S), subtitle, font=_font(13, "Bold"), fill=GOLD_TEXT + (200,), anchor="ms")

    base_y = HEADER + 300
    shadows = Image.new("RGBA", img.size)
    for entry in entries[:3]:
        cx = TOWERS[entry.rank][0]
        ImageDraw.Draw(shadows).ellipse(((cx - 66) * S, (base_y - 14) * S, (cx + 70) * S, (base_y + 20) * S),
                                        fill=(0, 0, 0, 110))
    img.alpha_composite(shadows.filter(ImageFilter.GaussianBlur(9 * S)))
    for entry in entries[:3]:
        cx, color = TOWERS[entry.rank][0], TOWERS[entry.rank][1]
        size = 76 if entry.rank == 1 else 64
        ring = Image.new("RGBA", ((size + 8) * S, (size + 8) * S))
        ImageDraw.Draw(ring).ellipse((0, 0, ring.width - 1, ring.height - 1), fill=color + (255,))
        ay = base_y + 30
        img.alpha_composite(ring, (int((cx - size / 2 - 4) * S), int((ay - 4) * S)))
        img.alpha_composite(_avatar_circle(entry.avatar, clean_name(entry.name), size, color),
                            (int((cx - size / 2) * S), int(ay * S)))
        _name(d, entry.name, cx, ay + size + 32, 22, 210)
        d.text((cx * S, (ay + size + 54) * S), f"#{entry.rank}  ·  LEVEL {entry.level}", font=_font(13, "SemiBold"),
               fill=MUTED + (255,), anchor="ms")

    mini = _chip(*TOWERS[1][1:], phase=0.4, width=30 * S)  # drawn at the still parts' size
    lift = 4 * S
    mini_stack = Image.new("RGBA", (mini.width, mini.height + 2 * lift))
    for i in range(3):
        mini_stack.alpha_composite(mini, (0, 2 * lift - i * lift))
    top = HEADER + TOWERS_H
    for entry in entries[3:]:
        _row(img, entry, top, mini_stack, signed)
        top += ROW_H
    if viewer:
        d.text((40 * S, (top + 26) * S), "YOU", font=_font(12, "ExtraBold"), fill=GOLD_TEXT + (220,), anchor="ls")
        _row(img, viewer, top + 30, mini_stack, signed)
    return img.resize((W, h), Image.LANCZOS)


def _palette(still: Image.Image, towers: Image.Image) -> Image.Image:
    """
    One palette for every frame: 125 colours for the felt and the rows (its soft light needs many greens, or it
    shows rings) and 130 for the chips and the counters. Index 255 stays free for see-through.
    """
    colors = []
    for part, count in ((still, 125), (towers, 130)):
        quantized = part.quantize(colors=count, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        colors += quantized.getpalette()[:count * 3]
    palette = Image.new("P", (1, 1))
    # the free index is a colour no pixel is near, so nothing turns see-through by being closest to it
    palette.putpalette(colors + [255, 0, 255] * (256 - len(colors) // 3))
    return palette


def _frame_font(size: int) -> ImageFont.FreeTypeFont:
    """The frames are drawn at their final size, not enlarged like the still parts."""
    font = ImageFont.truetype(str(FONT_FILE), size)
    font.set_variation_by_name("ExtraBold")
    return font


def _snow(frame: Image.Image, f: int, flakes: list[tuple[float, float, float, float]], bottom: int):
    """Snow over the towers only: the rows below stay the same in every frame, which keeps the GIF small."""
    d = ImageDraw.Draw(frame)
    for x, y, r, speed in flakes:
        fy = (y + f * speed) % bottom
        fx = x + 6 * math.sin((fy + x) / 40)
        d.ellipse((fx - r, fy - r, fx + r, fy + r), fill=(255, 255, 255, 200))


# ---------- the picture ----------

def render_chip_leaderboard(entries: list[LeaderboardEntry], total_players: int,
                            viewer: LeaderboardEntry | None = None, winter: bool = False, title: str = "Leaderboard",
                            subtitle: str | None = None, signed: bool = False) -> bytes:
    """
    entries are ordered from rank 1 and hold at most 10 players. signed shows amounts as +1,234 (the season's
    gains, which can be below zero).
    """
    podium = entries[:3]
    rows = len(entries[3:]) + (1.6 if viewer else 0)
    h = int(HEADER + TOWERS_H + rows * ROW_H + 30)
    heights = dict(zip([entry.rank for entry in podium], tower_heights([entry.balance for entry in podium])))
    subtitle = subtitle or f"{total_players:,} PLAYERS  ·  NET WORTH = BALANCE + CRYPTO + STOCKS"
    base = _base(entries, viewer, h, title, subtitle, signed)
    chips = {rank: _chip_set(TOWERS[rank][1:]) for rank in heights}
    base_y = HEADER + 300
    rng = random.Random(3)
    snow_bottom = HEADER + TOWERS_H - 40
    flakes = [(rng.uniform(0, W), rng.uniform(0, snow_bottom), rng.uniform(1.2, 2.8), rng.uniform(6, 12))
              for _ in range(50)]

    amount_font = _frame_font(26)
    frames = []
    # #3 and #2 start first and the winner finishes last, a beat after the others
    starts = {3: 0, 2: 2, 1: 5}
    for f in range(BUILD_FRAMES + 1):
        frame = base.copy()
        d = ImageDraw.Draw(frame)
        for entry in podium:
            rank = entry.rank
            span = BUILD_FRAMES - starts[rank]
            share = min(1.0, max(0.0, (f - starts[rank]) / span))
            eased = 1 - (1 - share) ** 2.4
            full = max(1, heights[rank] // CHIP_T)
            count = max(1, math.ceil(full * eased)) if share > 0 else 0
            falling = 0 if share >= 1 else (1 - (full * eased - (count - 1))) * 26
            cx = TOWERS[rank][0]
            if count:
                _stack(frame, chips[rank], cx, base_y, count, seed=rank, falling=max(0.0, falling))
            top = base_y - count * CHIP_T - max(0.0, falling) - 46  # above the top face and a falling chip
            shown = round(entry.balance * eased) if f < BUILD_FRAMES else entry.balance
            color = (255, 226, 130) if rank == 1 else TEXT
            d.text((cx, top), amount(shown, signed), font=amount_font, fill=color, anchor="ms")
        if winter:
            _snow(frame, f, flakes, snow_bottom)
        frames.append(frame.convert("RGB"))

    out = io.BytesIO()
    # one palette for all frames, taken from the finished picture: unchanged pixels stay the same colour index,
    # so the GIF only stores what moved
    palette = _palette(base.convert("RGB"), frames[-1].crop((0, HEADER, W, HEADER + 320)))
    indexed = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    # every frame after the first only keeps the pixels that changed; the rest is see-through (index 255), so the
    # frame below shows and long runs of it compress to almost nothing
    sparse = [indexed[0]]
    for before, now in zip(indexed, indexed[1:]):
        indices = [Image.frombytes("L", now.size, image.tobytes()) for image in (before, now)]  # colour numbers
        changed = ImageChops.difference(*indices).point(lambda v: 255 if v else 0)
        frame = Image.new("P", now.size, CLEAR)
        frame.putpalette(now.getpalette())
        frame.paste(now, mask=changed)
        sparse.append(frame)
    durations = [FRAME_MS] * BUILD_FRAMES + [HOLD_MS]
    sparse[0].save(out, format="GIF", save_all=True, append_images=sparse[1:], duration=durations, optimize=False,
                   disposal=1, transparency=CLEAR)
    return out.getvalue()
