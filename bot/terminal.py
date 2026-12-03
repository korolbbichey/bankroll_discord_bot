"""
The trading-terminal look of the money screens (crypto and stock markets, a crypto bet, the portfolio):
a dark glass screen in a brushed-metal bezel, with monospace text and lines that glow like a monitor's.

Drawing works in final pixels times SCALE, like the other cards. Glowing things are drawn onto a Glow's layer
and blurred together once, which keeps a card that is redrawn every 30 seconds cheap.
"""

import io
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .profile_card import ASSETS as ASSET_DIR, SCALE as S, _name_runs, _runs_width

FONTS = ASSET_DIR / "fonts"
AMBER = (255, 190, 90)
GREEN = (80, 235, 150)
RED = (255, 95, 95)
DIM = (120, 150, 140)
WHITE = (235, 240, 238)
OFF = (100, 106, 104)       # closed markets, paused coins
SCREEN = (8, 12, 14)
BEZEL_INSET = 30


@lru_cache(maxsize=None)
def mono(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "IBMPlexMono-Bold.ttf" if bold else "IBMPlexMono-Regular.ttf"
    return ImageFont.truetype(str(FONTS / name), size * S)


def width(text: str, size: int, bold: bool = False) -> float:
    return mono(size, bold).getlength(text) / S


def _brushed_metal(w: int, h: int) -> Image.Image:
    streaks = Image.effect_noise((10, h), 60).resize((w, h), Image.BICUBIC)
    fine = Image.effect_noise((max(1, w // 6), h), 30).resize((w, h), Image.BICUBIC)
    metal = Image.new("RGBA", (w, h), (44, 44, 50, 255))
    for noise, k in ((streaks, 6), (fine, 10)):
        metal.alpha_composite(Image.merge("RGBA", [Image.new("L", (w, h), 255)] * 3
                                          + [noise.point(lambda v, k=k: abs(v - 128) // k)]))
    return metal


@lru_cache(maxsize=16)
def _frame(w: int, h: int) -> Image.Image:
    """The bezel and the empty screen for a card of w×h final pixels."""
    img = _brushed_metal(w * S, h * S)
    d = ImageDraw.Draw(img)
    i = BEZEL_INSET
    d.rounded_rectangle(((i - 3) * S, (i - 3) * S, (w - i + 3) * S, (h - i + 3) * S), radius=18 * S,
                        fill=(12, 12, 14, 255))
    screen = Image.new("RGBA", ((w - 2 * i) * S, (h - 2 * i) * S), SCREEN + (255,))
    lines = Image.new("RGBA", screen.size)
    ld = ImageDraw.Draw(lines)
    for y in range(0, screen.height, 3 * S):  # faint scanlines
        ld.line((0, y, screen.width, y), fill=(255, 255, 255, 6), width=S)
    screen.alpha_composite(lines)
    mask = Image.new("L", screen.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, screen.width - 1, screen.height - 1), radius=14 * S, fill=255)
    img.paste(screen, (i * S, i * S), mask)
    return img


def canvas(w: int, h: int) -> Image.Image:
    return _frame(w, h).copy()


@lru_cache(maxsize=16)
def _sheen(w: int, h: int) -> Image.Image:
    """A soft reflection across the glass."""
    band = Image.new("L", (w * S, h * S), 0)
    ImageDraw.Draw(band).polygon([(w * 0.55 * S, 0), (w * 0.75 * S, 0), (w * 0.35 * S, h * S), (w * 0.15 * S, h * S)],
                                 fill=12)
    sheen = Image.new("RGBA", band.size, (255, 255, 255, 0))
    sheen.putalpha(band.filter(ImageFilter.GaussianBlur(60 * S)))
    return sheen


class Glow:
    """Things that glow: draw them on .draw (or .strong for big text), then apply() once."""

    def __init__(self, img: Image.Image):
        self.img = img
        self.layer = Image.new("RGBA", img.size)
        self.draw = ImageDraw.Draw(self.layer)
        self.big = Image.new("RGBA", img.size)
        self.strong = ImageDraw.Draw(self.big)

    def apply(self):
        for layer, blur in ((self.layer, 3), (self.big, 6)):
            if layer.getbbox():
                self.img.alpha_composite(layer.filter(ImageFilter.GaussianBlur(blur * S)))
                self.img.alpha_composite(layer)


def blend(img: Image.Image, draw_fn):
    """Translucent shapes go on their own layer: drawn straight onto the card they would replace its pixels."""
    layer = Image.new("RGBA", img.size)
    draw_fn(ImageDraw.Draw(layer))
    img.alpha_composite(layer)


def text(draw, xy, value, size, color, bold=False, anchor="ls"):
    draw.text((xy[0] * S, xy[1] * S), value, font=mono(size, bold), fill=color, anchor=anchor)


def arrow(draw, x, y, size, up: bool, color):
    """A small up or down triangle, centred on (x, y): the mono font has no ▲ ▼."""
    h = size / 2
    points = [(x, y - h), (x + h, y + h * 0.8), (x - h, y + h * 0.8)] if up else \
        [(x, y + h), (x + h, y - h * 0.8), (x - h, y - h * 0.8)]
    draw.polygon([(px * S, py * S) for px, py in points], fill=color)


def name_text(draw, xy, name: str, size: int, color, anchor="l"):
    """A player's name: Montserrat with the bot's fallback for Chinese and Japanese (the mono font has neither)."""
    runs = _name_runs(name, size, "Bold")
    x = xy[0] - (_runs_width(runs) / S if anchor == "r" else _runs_width(runs) / S / 2 if anchor == "m" else 0)
    for part, font in runs:
        draw.text((x * S, xy[1] * S), part, font=font, fill=color, anchor="ls")
        x += font.getlength(part) / S
    return x


def header(img: Image.Image, glow: Glow, w: int, title: str, subtitle: str, status: str = "", status_color=RED,
           name: str | None = None):
    """Title, subtitle and a status light at the top right, then a rule. `name` starts the subtitle, uppercased."""
    text(glow.draw, (62, 82), title, 26, AMBER + (255,), bold=True)
    x = 62
    if name:
        x = name_text(glow.draw, (62, 108), name.upper(), 13, DIM + (255,)) + 4
        subtitle = "· " + subtitle
    text(glow.draw, (x, 108), subtitle, 13, DIM + (255,))
    if status:
        sx = w - 62 - width(status, 17, True)
        glow.draw.ellipse(((sx - 20) * S, 66 * S, (sx - 8) * S, 78 * S), fill=status_color + (255,))
        text(glow.draw, (sx, 79), status, 17, status_color + (255,), bold=True)
    ImageDraw.Draw(img).line((62 * S, 126 * S, (w - 62) * S, 126 * S), fill=DIM + (90,), width=S)


def zebra(img: Image.Image, w: int, y: float, height: float):
    blend(img, lambda d: d.rectangle((48 * S, y * S, (w - 48) * S, (y + height) * S), fill=(255, 255, 255, 7)))


def sparkline(draw, values: list[float], box, color, width_px: float = 2):
    x0, y0, x1, y1 = box
    if len(values) < 2:
        return
    lo, hi = min(values), max(values)
    draw.line([((x0 + (x1 - x0) * i / (len(values) - 1)) * S, (y1 - (y1 - y0) * (v - lo) / ((hi - lo) or 1)) * S)
               for i, v in enumerate(values)], fill=color + (255,), width=int(width_px * S), joint="curve")


def finish(img: Image.Image, w: int, h: int, sheen: bool = True) -> bytes:
    if sheen:
        img.alpha_composite(_sheen(w, h))
    final = img.resize((w, h), Image.LANCZOS)
    corners = Image.new("L", (w * 4, h * 4), 0)
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, w * 4 - 1, h * 4 - 1), radius=28 * 4, fill=255)
    final.putalpha(corners.resize((w, h), Image.LANCZOS))
    output = io.BytesIO()
    final.save(output, format="PNG", optimize=True)
    return output.getvalue()
