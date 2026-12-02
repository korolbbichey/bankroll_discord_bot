"""
Pictures for /crypto: the market overview and a bet's card (live, then its result), in the profile card's style.
Coins are shown as a letter in the coin's color, not their logos (those are other people's trademarks).
"""

import io
import math
from dataclasses import dataclass

from PIL import Image, ImageDraw

from .config import CRYPTO_TRADE_FEE
from .profile_card import BACKGROUND_BOTTOM, BACKGROUND_TOP, MUTED, PANEL, SCALE as S, TEXT, _font

W = 1000
GREEN, RED, GOLD = (46, 204, 113), (231, 76, 60), (255, 206, 84)
GRID = (48, 46, 64)
UP_CANDLE, DOWN_CANDLE = (38, 166, 154), (239, 83, 80)
ENTRY_TAG, ENTRY_TAG_TEXT = (225, 225, 235), (25, 25, 35)
# Seconds per candle by bet length: about 35 candles for a 1-minute bet, 50 for the longer ones.
CANDLE_SECONDS = {1: 10, 5: 30, 10: 60}
COINS = {
    "BTC": ("Bitcoin", (247, 147, 26)), "ETH": ("Ethereum", (120, 140, 240)), "SOL": ("Solana", (160, 90, 255)),
    "BNB": ("BNB", (243, 186, 47)), "XRP": ("XRP", (170, 180, 200)), "DOGE": ("Dogecoin", (200, 170, 60)),
    "LINK": ("Chainlink", (55, 91, 210)), "AVAX": ("Avalanche", (232, 65, 66)), "SUI": ("Sui", (77, 162, 255)),
    "HBAR": ("Hedera", (84, 84, 98)),
}
# Stocks are drawn like coins: a letter on the company's color.
STOCK_INFO = {
    "NVDA": ("Nvidia", (118, 185, 0)), "AAPL": ("Apple", (150, 150, 165)), "GOOGL": ("Alphabet", (66, 133, 244)),
    "TSLA": ("Tesla", (204, 30, 40)), "SPY": ("S&P 500 ETF", (30, 110, 170)), "QQQ": ("Nasdaq-100 ETF", (0, 160, 200)),
    "MSTR": ("Strategy", (215, 100, 40)), "SPCX": ("SpaceX", (110, 120, 150)), "HOOD": ("Robinhood", (40, 190, 60)),
    "GLD": ("Gold ETF", (212, 175, 55)),
}
ASSETS = {**COINS, **STOCK_INFO}
RESULT_COLORS = {"won": GREEN, "lost": RED, "push": MUTED}


@dataclass
class BetCard:
    coin: str
    up: bool
    bet: int
    minutes: int
    payout_if_won: int
    entry: float
    entry_at: float
    ends_at: float
    points: list[tuple[float, float]]   # (time, price) from a while before the bet up to now or the close
    now: float
    status: str = "open"                # open, won, lost or push
    close: float | None = None
    winnings: int = 0                   # coins won (won) or lost (lost)
    balance: int | None = None
    crowd: tuple[int, int] | None = None  # (bets on up, bets on down) lately, or None if too few to show


def price_text(price: float) -> str:
    """As many decimals as the exchange quotes: $72.06 for SOL, $9.385 for LINK, $0.9514 for XRP."""
    for at_least, decimals in ((10, 2), (1, 3), (0.1, 4), (0.01, 5)):
        if price >= at_least:
            return f"${price:,.{decimals}f}"
    return f"${price:.8f}"


def history_minutes(minutes: int) -> int:
    """How much of the chart comes before the bet."""
    return max(5, minutes * 4)


# ---------- drawing helpers (coordinates in final pixels) ----------

def _canvas(height: int) -> Image.Image:
    img = Image.new("RGBA", (W * S, height * S))
    draw = ImageDraw.Draw(img)
    for y in range(height * S):
        t = y / (height * S)
        draw.line([(0, y), (W * S, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(BACKGROUND_TOP, BACKGROUND_BOTTOM)))
    return img


def _png(img: Image.Image) -> bytes:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), radius=28 * S, fill=255)
    img.putalpha(mask)
    img = img.resize((img.width // S, img.height // S), Image.LANCZOS)
    output = io.BytesIO()
    img.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _text(draw, xy, value, size, color=TEXT, weight="Bold", anchor="la"):
    draw.text((xy[0] * S, xy[1] * S), value, font=_font(size, weight), fill=color, anchor=anchor)


def _width(value: str, size: int, weight="Bold") -> float:
    return _font(size, weight).getlength(value) / S


def _panel(img, box, fill=PANEL, radius=18):
    layer = Image.new("RGBA", img.size)
    ImageDraw.Draw(layer).rounded_rectangle([v * S for v in box], radius=radius * S, fill=fill)
    img.alpha_composite(layer)


def _coin_badge(draw, x, y, r, coin):
    color = ASSETS[coin][1]
    draw.ellipse(((x - r) * S, (y - r) * S, (x + r) * S, (y + r) * S), fill=color)
    draw.ellipse(((x - r + 4) * S, (y - r + 4) * S, (x + r - 4) * S, (y + r - 4) * S), outline=(255, 255, 255, 90),
                 width=2 * S)
    _text(draw, (x, y), coin[0], int(r * 1.05), (255, 255, 255), anchor="mm")


def _arrow(draw, x, y, size, up, color):
    half = size / 2
    points = [(x, y - half), (x + half, y + half), (x - half, y + half)] if up else \
        [(x, y + half), (x + half, y - half), (x - half, y - half)]
    draw.polygon([(px * S, py * S) for px, py in points], fill=color)


def _pill(img, x, y, label, color, up, size=20, pad=14):
    width = _width(label, size) + pad * 2 + size + 6
    height = size + 18
    _panel(img, (x, y, x + width, y + height), fill=color + (60,), radius=height // 2)
    draw = ImageDraw.Draw(img)
    _arrow(draw, x + pad + size / 2 - 2, y + height / 2, size * 0.7, up, color)
    _text(draw, (x + pad + size + 6, y + height / 2), label, size, anchor="lm")


def _dashed(draw, start, end, color, dash=10, gap=8, width=2):
    (x0, y0), (x1, y1) = start, end
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if not length:
        return
    position = 0.0
    while position < length:
        a, b = position / length, min(position + dash, length) / length
        draw.line([((x0 + (x1 - x0) * a) * S, (y0 + (y1 - y0) * a) * S),
                   ((x0 + (x1 - x0) * b) * S, (y0 + (y1 - y0) * b) * S)], fill=color, width=width * S)
        position += dash + gap


# ---------- the bet card ----------

def _nice_step(raw: float) -> float:
    """A round step for the price scale: 1, 2, 2.5 or 5 times a power of ten."""
    power = 10 ** math.floor(math.log10(raw))
    return next(m * power for m in (1, 2, 2.5, 5, 10) if raw <= m * power)


def _scale_text(value: float, step: float) -> str:
    power = math.floor(math.log10(step))
    decimals = max(0, -power + (1 if round(step / 10 ** power, 1) == 2.5 else 0))
    return f"{value:,.{decimals}f}"


def _tag(img, x, y, text, fill, color=(255, 255, 255)):
    """A price in a colored box on the price scale."""
    width, height = _width(text, 13, "SemiBold") + 14, 22
    _panel(img, (x, y - height / 2, x + width, y + height / 2), fill=fill, radius=5)
    _text(ImageDraw.Draw(img), (x + 7, y), text, 13, color, "SemiBold", "lm")


def _candles(points, start, size):
    """(middle time, open, high, low, close) per `size` seconds; a candle opens at the previous one's close."""
    buckets: dict[int, list[float]] = {}
    for t, price in points:
        buckets.setdefault(int((t - start) // size), []).append(price)
    candles, previous = [], points[0][1] if points else None
    for n in sorted(buckets):
        prices = buckets[n]
        candles.append((start + (n + 0.5) * size, previous, max([previous] + prices), min([previous] + prices),
                        prices[-1]))
        previous = prices[-1]
    return candles


def _bet_chart(img, box, card: BetCard):
    """Candles like an exchange chart, with a price scale on the right and the minutes around the bet below."""
    left, top, right, bottom = box[0], box[1], box[2] - 92, box[3] - 22
    start = card.entry_at - history_minutes(card.minutes) * 60
    end = card.ends_at
    points = [p for p in card.points if start <= p[0] <= max(end, card.now)]
    last = card.close if card.close is not None else (points[-1][1] if points else card.entry)
    prices = [p for _, p in points] + [card.entry, last]
    lo, hi = min(prices), max(prices)
    span = (hi - lo) or card.entry * 0.001 or 1
    lo, hi = lo - span * 0.12, hi + span * 0.12

    def x_at(t):
        return left + (right - left) * min(1.0, max(0.0, (t - start) / (end - start)))

    def y_at(price):
        return bottom - (bottom - top) * (price - lo) / (hi - lo)

    if card.status == "open":  # is the bet winning right now?
        color = MUTED if last == card.entry else GREEN if (last > card.entry) == card.up else RED
    else:
        color = RESULT_COLORS[card.status]

    # the bet's own minutes, shaded (in the result's color once it's over)
    layer = Image.new("RGBA", img.size)
    shade = (255, 255, 255, 10) if card.status == "open" else color + (26,)
    ImageDraw.Draw(layer).rectangle((x_at(card.entry_at) * S, top * S, x_at(end) * S, bottom * S), fill=shade)
    img.alpha_composite(layer)
    draw = ImageDraw.Draw(img)

    # time scale: minutes before the bet, its start and its end (not clock times: players are in different zones)
    tick = card.minutes * 60
    n = -int((card.entry_at - start) // tick)
    while card.entry_at + n * tick <= end + 1:
        t = card.entry_at + n * tick
        x = x_at(t)
        if n:
            draw.line([(x * S, top * S), (x * S, bottom * S)], fill=GRID, width=S)
        label = "bet" if n == 0 else "end" if abs(t - end) < 1 else f"−{-n * card.minutes}m"
        _text(draw, (x, bottom + 14), label, 12, TEXT if label in ("bet", "end") else MUTED, "SemiBold", "mm")
        n += 1

    # price scale; the entry and current price tags go on it, so labels near them are left out
    entry_y, last_y = y_at(card.entry), y_at(last)
    tag_y = last_y if abs(last_y - entry_y) >= 22 else entry_y + (22 if last_y >= entry_y else -22)
    step = _nice_step((hi - lo) / 4)
    value = math.ceil(lo / step) * step
    while value <= hi:
        y = y_at(value)
        draw.line([(left * S, y * S), (right * S, y * S)], fill=GRID, width=S)
        if abs(y - entry_y) > 20 and abs(y - tag_y) > 20:
            _text(draw, (right + 10, y), _scale_text(value, step), 13, MUTED, "Medium", "lm")
        value += step

    size = CANDLE_SECONDS.get(card.minutes, 10)
    body = max(2.0, (right - left) * size / (end - start) * 0.68)
    for t, o, h, l, c in _candles(points, start, size):
        x = x_at(t)
        fill = UP_CANDLE if c >= o else DOWN_CANDLE
        draw.line([(x * S, y_at(h) * S), (x * S, y_at(l) * S)], fill=fill, width=max(1, int(1.5 * S)))
        y0, y1 = sorted((y_at(o), y_at(c)))
        draw.rectangle(((x - body / 2) * S, y0 * S, (x + body / 2) * S, max(y1, y0 + 1.5) * S), fill=fill)

    _dashed(draw, (left, entry_y), (right, entry_y), (255, 255, 255, 130), dash=6, gap=5)
    ex = x_at(card.entry_at)
    draw.ellipse(((ex - 6) * S, (entry_y - 6) * S, (ex + 6) * S, (entry_y + 6) * S), fill=TEXT)
    lx = x_at(end if card.status != "open" else points[-1][0] if points else card.entry_at)
    _dashed(draw, (lx, last_y), (right, last_y), color + (200,), dash=3, gap=3, width=1)
    if card.status == "open":
        _dashed(draw, (x_at(end), top), (x_at(end), bottom), (255, 255, 255, 140), dash=6, gap=5)
    else:
        draw.ellipse(((lx - 5) * S, (last_y - 5) * S, (lx + 5) * S, (last_y + 5) * S), fill=color)
    _tag(img, right + 4, entry_y, price_text(card.entry)[1:], ENTRY_TAG, ENTRY_TAG_TEXT)
    _tag(img, right + 4, tag_y, price_text(last)[1:], color)


def render_bet_card(card: BetCard) -> bytes:
    height = 540
    img = _canvas(height)
    draw = ImageDraw.Draw(img)
    name = COINS[card.coin][0]

    _coin_badge(draw, 72, 72, 32, card.coin)
    _text(draw, (118, 52), name.upper(), 30)
    _text(draw, (118, 92), f"{card.coin}/USDT · {card.minutes} min bet", 17, MUTED, "Medium", "lm")
    label = f"{'UP' if card.up else 'DOWN'} · {card.bet:,}"
    pays = f"pays {card.payout_if_won:,}"
    pill_x = W - 40 - _width(pays, 18, "SemiBold") - 30 - (_width(label, 20) + 54)
    _pill(img, pill_x, 54, label, GREEN if card.up else RED, card.up)
    draw = ImageDraw.Draw(img)
    _text(draw, (W - 40, 72), pays, 18, MUTED, "SemiBold", "rm")

    _panel(img, (40, 125, W - 40, 395))
    _bet_chart(img, (60, 150, W - 60, 375), card)
    draw = ImageDraw.Draw(img)

    last = card.close if card.close is not None else (card.points[-1][1] if card.points else card.entry)
    change = (last - card.entry) / card.entry * 100 if card.entry else 0.0
    color = GREEN if change > 0 else RED if change < 0 else MUTED
    _text(draw, (60, 425), "ENTRY", 14, MUTED, "SemiBold")
    _text(draw, (60, 448), price_text(card.entry), 24)
    _text(draw, (330, 425), "NOW" if card.status == "open" else "CLOSE", 14, MUTED, "SemiBold")
    _text(draw, (330, 448), price_text(last), 24)
    if change:
        _arrow(draw, 330 + _width(price_text(last), 24) + 22, 463, 14, change > 0, color)
    _text(draw, (330, 488), f"{change:+.3f}%", 17, color, "SemiBold")

    if card.status == "open":
        left = max(0, int(card.ends_at - card.now))
        _text(draw, (W - 60, 425), "TIME LEFT", 14, MUTED, "SemiBold", "ra")
        _text(draw, (W - 60, 448), f"{left // 60}:{left % 60:02d}", 30, GOLD, anchor="ra")
        if card.crowd:
            up, down = card.crowd
            share = up / (up + down)
            bar_left, bar_right, y = 600, W - 60, 500
            leader = f"{share:.0%} bet UP" if share >= 0.5 else f"{1 - share:.0%} bet DOWN"
            _text(draw, (bar_left, 488), f"{leader} on {card.coin} today", 14, MUTED, "SemiBold", "ls")
            draw.rounded_rectangle((bar_left * S, y * S, bar_right * S, (y + 10) * S), radius=5 * S, fill=RED)
            if share:
                draw.rounded_rectangle((bar_left * S, y * S, (bar_left + max(10, (bar_right - bar_left) * share)) * S,
                                        (y + 10) * S), radius=5 * S, fill=GREEN)
    else:
        big = {"won": f"WIN +{card.winnings:,}", "lost": f"LOSS −{card.winnings:,}", "push": "PUSH"}[card.status]
        _text(draw, (W - 60, 470), big, 46, RESULT_COLORS[card.status], anchor="rm")
        under = "Price didn't move: bet returned" if card.status == "push" else ""
        if card.balance is not None:
            under = (under + " · " if under else "") + f"Balance {card.balance:,}"
        _text(draw, (W - 60, 512), under, 16, MUTED, "Medium", "rm")
    return _png(img)


# ---------- the market overview ----------

def render_market_card(series: dict[str, list[tuple[float, float]]], paused: set[str] = frozenset(),
                       title: str = "CRYPTO MARKET", subtitle: str = "Live prices · last hour · press a coin below to bet",
                       paused_label: str = "PAUSED", paused_text: str = "Trading paused on the exchange") -> bytes:
    """
    Every coin's (or stock's) price, its change over the series (the last hour) and a small chart.
    Paused coins and closed stocks say so, still with their last price.
    """
    cols = 3
    tile_w, tile_h, gap = 293, 120, 14
    rows = (len(series) + cols - 1) // cols
    height = 120 + rows * tile_h + (rows - 1) * gap + 40
    img = _canvas(height)
    draw = ImageDraw.Draw(img)
    _text(draw, (40, 46), title, 32)
    _text(draw, (40, 88), subtitle, 17, MUTED, "Medium")
    _text(draw, (W - 40, 60), "LIVE", 18, GREEN, anchor="rm")
    dot_x = W - 40 - _width("LIVE", 18) - 16
    draw.ellipse(((dot_x - 6) * S, 54 * S, (dot_x + 6) * S, 66 * S), fill=GREEN)

    for n, (coin, points) in enumerate(series.items()):
        x = 40 + (n % cols) * (tile_w + gap)
        y = 120 + (n // cols) * (tile_h + gap)
        _panel(img, (x, y, x + tile_w, y + tile_h))
        draw = ImageDraw.Draw(img)
        _coin_badge(draw, x + 34, y + 36, 20, coin)
        _text(draw, (x + 64, y + 36), coin, 22, anchor="lm")
        if coin in paused:
            _text(draw, (x + tile_w - 16, y + 36), paused_label, 15, MUTED, "SemiBold", "rm")
            if points:
                _text(draw, (x + 18, y + 88), price_text(points[-1][1]), 19, MUTED, "SemiBold", "lm")
                _text(draw, (x + tile_w - 16, y + 88), "last price", 14, MUTED, "Medium", "rm")
            else:
                _text(draw, (x + 18, y + 88), paused_text, 15, MUTED, "Medium", "lm")
            continue
        if not points:
            _text(draw, (x + 18, y + 88), "no price yet", 17, MUTED, "Medium", "lm")
            continue
        first, last = points[0][1], points[-1][1]
        change = round((last - first) / first * 100, 2) if first else 0.0
        change = change or 0.0  # no "-0.00%"
        color = GREEN if change >= 0 else RED
        _text(draw, (x + tile_w - 16, y + 36), f"{change:+.2f}%", 17, color, "SemiBold", "rm")
        _text(draw, (x + 18, y + 88), price_text(last), 19, TEXT, "SemiBold", "lm")
        if len(points) > 1:
            prices = [p for _, p in points]
            lo, hi = min(prices), max(prices)
            t0, t1 = points[0][0], points[-1][0]
            sx0, sx1, sy0, sy1 = x + 168, x + tile_w - 16, y + 70, y + 106
            line = [((sx0 + (sx1 - sx0) * (t - t0) / ((t1 - t0) or 1)) * S,
                     (sy1 - (sy1 - sy0) * (p - lo) / ((hi - lo) or 1)) * S) for t, p in points]
            draw.line(line, fill=color, width=2 * S, joint="curve")
    return _png(img)


# ---------- the portfolio ----------

CASH = (205, 203, 218)  # light, so it can't be mistaken for a grey coin like HBAR
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def amount_text(amount: float) -> str:
    """Crypto amounts: 25,000 DOGE, 18.5 SOL, 0.04120 BTC, 0.00001230 BTC."""
    if amount >= 1000:
        return f"{amount:,.0f}"
    if amount >= 1:
        return f"{amount:,.2f}".rstrip("0").rstrip(".")
    if amount <= 0:
        return "0"
    decimals = min(8, max(5, 3 - math.floor(math.log10(amount))))
    return f"{amount:.{decimals}f}"


def signed(value: int) -> str:
    return f"+{value:,}" if value >= 0 else f"−{-value:,}"


@dataclass
class Holding:
    coin: str
    amount: float
    avg_price: float
    cost: float               # bot coins paid for it, fees included
    price: float | None       # now; None if there is no price for the coin

    @property
    def value(self) -> float:
        return self.amount * self.price if self.price is not None else 0.0


@dataclass
class PortfolioCard:
    name: str
    balance: int
    holdings: list[Holding]
    history: list[tuple[float, int]]  # (time, net worth) over the last week, oldest first
    now: float


def _week_chart(img, box, card: PortfolioCard, worth: int):
    """Net worth over the last 7 days: weekday gridlines, the line wherever there is history."""
    draw = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    start = card.now - 7 * 86400
    _text(draw, (x0, y0 - 30), "LAST 7 DAYS", 15, MUTED, "SemiBold")
    for n in range(8):
        x = x0 + (x1 - x0) * n / 7
        draw.line((x * S, y0 * S, x * S, y1 * S), fill=GRID, width=S)
        at = start + n * 86400
        label = "now" if n == 7 else WEEKDAYS[int((at // 86400 + 3) % 7)]  # 1 Jan 1970 was a Thursday
        _text(draw, (x, y1 + 18), label, 13, MUTED, "Medium", "mm")
    points = [(t, w) for t, w in card.history if t >= start] + [(card.now, worth)]
    if len(points) < 3:
        _text(draw, ((x0 + x1) / 2, (y0 + y1) / 2), "The chart fills in hour by hour", 16, MUTED, "Medium", "mm")
        return
    values = [w for _, w in points]
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.08 or max(1, hi * 0.01)
    lo, hi = lo - pad, hi + pad
    change = points[-1][1] - points[0][1]
    color = GREEN if change >= 0 else RED
    line = [((x0 + (x1 - x0) * (t - start) / (card.now - start)) * S, (y1 - (y1 - y0) * (w - lo) / (hi - lo)) * S)
            for t, w in points]
    draw.line(line, fill=color, width=3 * S, joint="curve")
    lx, ly = line[-1]
    draw.ellipse((lx - 6 * S, ly - 6 * S, lx + 6 * S, ly + 6 * S), fill=color)
    percent = f" ({change / points[0][1] * 100:+.1f}%)" if points[0][1] else ""
    _text(draw, (x1, y0 - 30), f"{signed(change)}{percent}", 15, color, "SemiBold", "ra")


def render_portfolio_card(card: PortfolioCard) -> bytes:
    holdings = card.holdings
    value = sum(h.value for h in holdings)
    cost = sum(h.cost for h in holdings)
    worth = card.balance + int(value)
    rows_top = 460
    height = (rows_top + len(holdings) * 60 + 40) if holdings else 420
    img = _canvas(height)
    draw = ImageDraw.Draw(img)
    _text(draw, (40, 46), "PORTFOLIO", 32)
    coins = sum(h.coin not in STOCK_INFO for h in holdings)
    stocks = len(holdings) - coins
    parts = [f"{n} {word}{'s' if n != 1 else ''}" for n, word in ((coins, "coin"), (stocks, "stock")) if n]
    count = " and ".join(parts) or "nothing yet"
    _text(draw, (40, 88), f"{card.name} · {count} · live prices", 17, MUTED, "Medium")

    _panel(img, (40, 120, W - 40, 320))
    draw = ImageDraw.Draw(img)
    _text(draw, (68, 148), "NET WORTH", 15, MUTED, "SemiBold")
    _text(draw, (68, 172), f"{worth:,}", 52)
    if holdings:
        profit = round(value - cost)
        color = GREEN if profit >= 0 else RED
        _arrow(draw, 76, 254, 14, profit >= 0, color)
        percent = f" ({profit / cost * 100:+.1f}%)" if cost else ""
        _text(draw, (90, 254), f"{signed(profit)}{percent} on investments", 18, color, "SemiBold", "lm")
    _text(draw, (68, 290), f"Cash {card.balance:,} · invested {int(value):,}", 16, MUTED, "Medium", "lm")
    _week_chart(img, (440, 178, W - 70, 280), card, worth)
    draw = ImageDraw.Draw(img)

    if not holdings:
        _text(draw, (40, 360), "Nothing yet. Press Buy, or use /crypto buy or /stocks buy: it all follows the real price,",
              17, MUTED, "Medium")
        _text(draw, (40, 386), f"1 coin here = $1. Every buy and sell has a {CRYPTO_TRADE_FEE:.0%} fee.", 17,
              MUTED, "Medium")
        return _png(img)

    # where the coins are: a bar split by coin, then a legend
    top = 348
    parts = [(h.coin, h.value) for h in holdings] + [("cash", max(card.balance, 0))]
    parts = [(coin, part) for coin, part in parts if part > 0] or [("cash", 0)]  # no "Cash 0%"
    total = sum(part for _, part in parts) or 1
    x = 40
    for n, (coin, part) in enumerate(parts):
        w = (W - 80) * part / total
        gap = 3 if n < len(parts) - 1 and w > 6 else 0  # a sliver gets no gap, or it would end before it starts
        if w >= 1:
            fill = CASH if coin == "cash" else ASSETS.get(coin, ("", MUTED))[1]
            draw.rectangle((x * S, top * S, (x + w - gap) * S, (top + 12) * S), fill=fill)
        x += w
    x = 40
    for coin, part in parts:
        fill = CASH if coin == "cash" else ASSETS.get(coin, ("", MUTED))[1]
        share = part / total
        label = f"{'Cash' if coin == 'cash' else coin} {'<1%' if 0 < share < 0.005 else f'{share:.0%}'}"
        if x + _width(label, 14, "Medium") + 16 > W - 40:
            break
        draw.rectangle((x * S, (top + 30) * S, (x + 10) * S, (top + 40) * S), fill=fill)
        _text(draw, (x + 16, top + 35), label, 14, MUTED, "Medium", "lm")
        x += _width(label, 14, "Medium") + 40

    columns = [("ASSET", 40, "la"), ("HOLDING", 330, "ra"), ("AVG BUY", 490, "ra"), ("PRICE", 650, "ra"),
               ("VALUE", 800, "ra"), ("PROFIT", W - 40, "ra")]
    y = rows_top - 30
    for label, cx, anchor in columns:
        _text(draw, (cx, y), label, 13, MUTED, "SemiBold", anchor)
    y = rows_top
    for h in holdings:
        draw.line((40 * S, y * S, (W - 40) * S, y * S), fill=GRID, width=S)
        mid = y + 30
        if h.coin in ASSETS:
            _coin_badge(draw, 58, mid, 16, h.coin)
        _text(draw, (84, mid), h.coin, 19, TEXT, "Bold", "lm")
        _text(draw, (84 + _width(h.coin, 19) + 8, mid + 1), ASSETS.get(h.coin, ("",))[0], 14, MUTED, "Medium", "lm")
        _text(draw, (330, mid), amount_text(h.amount), 17, TEXT, "SemiBold", "rm")
        _text(draw, (490, mid), price_text(h.avg_price), 16, MUTED, "Medium", "rm")
        _text(draw, (650, mid), price_text(h.price) if h.price is not None else "—", 16, TEXT, "Medium", "rm")
        _text(draw, (800, mid), f"{int(h.value):,}", 17, TEXT, "SemiBold", "rm")
        gain = round(h.value - h.cost)
        color = GREEN if gain >= 0 else RED
        _text(draw, (W - 40, mid - 9), f"{gain / h.cost * 100:+.1f}%" if h.cost else "", 16, color, "SemiBold", "rm")
        _text(draw, (W - 40, mid + 12), signed(gain), 13, color, "Medium", "rm")
        y += 60
    return _png(img)


@dataclass
class TradeCard:
    side: str        # 'buy' or 'sell'
    coin: str
    amount: float
    price: float
    coins: int       # paid in total (buy) or received after the fee (sell)
    fee: int
    held: float
    balance: int
    profit: int | None = None
    avg_price: float | None = None  # sell: the average price the sold coins were bought at


def render_trade_card(card: TradeCard) -> bytes:
    """The receipt of a buy or a sell."""
    img = _canvas(330)
    draw = ImageDraw.Draw(img)
    name = ASSETS.get(card.coin, (card.coin,))[0]
    if card.coin in ASSETS:
        _coin_badge(draw, 70, 70, 30, card.coin)
    _text(draw, (116, 52), f"{'BOUGHT' if card.side == 'buy' else 'SOLD'} {name.upper()}", 28)
    market = f"{card.coin} stock" if card.coin in STOCK_INFO else f"{card.coin}/USDT"
    _text(draw, (116, 92), f"{market} · {price_text(card.price)}", 16, MUTED, "Medium", "lm")
    if card.side == "buy":
        big, big_color = f"+{amount_text(card.amount)} {card.coin}", TEXT
        cells = [("PRICE", price_text(card.price)), ("SPENT", f"{card.coins:,}"),
                 (f"FEE {CRYPTO_TRADE_FEE:.0%}", f"{card.fee:,}"),
                 ("BALANCE", f"{card.balance:,}")]
        note = f"You hold {amount_text(card.held)} {card.coin}"
    else:
        profit = card.profit or 0
        big = f"{signed(profit)} {'profit' if profit >= 0 else 'loss'}"
        big_color = GREEN if profit >= 0 else RED
        paid = card.coins - profit
        cells = [("SOLD", f"{amount_text(card.amount)} {card.coin}")]
        if card.avg_price:
            cells.append(("BOUGHT AT", price_text(card.avg_price)))
        cells += [("SOLD AT", price_text(card.price)), ("RECEIVED", f"{card.coins:,} (fee {card.fee:,})"),
                  ("BALANCE", f"{card.balance:,}")]
        kind = "stock" if card.coin in STOCK_INFO else "coin"
        note = f"{profit / paid * 100:+.1f}% on this {kind}" if paid > 0 else ""
        if card.held > 0:
            note = (note + " · " if note else "") + f"{amount_text(card.held)} {card.coin} left"
    _text(draw, (40, 150), big, 46, big_color)
    _panel(img, (40, 222, W - 40, 290))
    draw = ImageDraw.Draw(img)
    step = (W - 80 - 56) / len(cells)  # 4 cells of 216 px, 5 of 173
    size = 18 if len(cells) <= 4 else 17
    for n, (label, value) in enumerate(cells):
        _text(draw, (68 + n * step, 240), label, 13, MUTED, "SemiBold")
        _text(draw, (68 + n * step, 262), value, size, TEXT, "SemiBold")
    _text(draw, (W - 40, 70), note, 16, MUTED, "Medium", "rm")
    return _png(img)
