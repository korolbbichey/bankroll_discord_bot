"""
Pictures for the money screens. The crypto and stock markets, a crypto bet and the portfolio look like a trading
terminal (bot/terminal.py); a buy or a sell is a paper ticket on a casino table.
Coins and stocks are shown as their ticker and a dot in their color, not their logos (other people's trademarks).
"""

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter

from . import terminal as t
from .config import CRYPTO_TRADE_FEE
from .profile_card import SCALE as S, _font

W = 1000
# Seconds per candle by bet length: about 35 candles for a 1-minute bet, 50 for the longer ones.
CANDLE_SECONDS = {1: 10, 5: 30, 10: 60}
COINS = {
    "BTC": ("Bitcoin", (247, 147, 26)), "ETH": ("Ethereum", (120, 140, 240)), "SOL": ("Solana", (160, 90, 255)),
    "BNB": ("BNB", (243, 186, 47)), "XRP": ("XRP", (170, 180, 200)), "DOGE": ("Dogecoin", (200, 170, 60)),
    "LINK": ("Chainlink", (55, 91, 210)), "AVAX": ("Avalanche", (232, 65, 66)), "SUI": ("Sui", (77, 162, 255)),
    "HBAR": ("Hedera", (84, 84, 98)),
}
STOCK_INFO = {
    "NVDA": ("Nvidia", (118, 185, 0)), "AAPL": ("Apple", (150, 150, 165)), "GOOGL": ("Alphabet", (66, 133, 244)),
    "TSLA": ("Tesla", (204, 30, 40)), "SPY": ("S&P 500 ETF", (30, 110, 170)), "QQQ": ("Nasdaq-100 ETF", (0, 160, 200)),
    "MSTR": ("Strategy", (215, 100, 40)), "SPCX": ("SpaceX", (110, 120, 150)), "HOOD": ("Robinhood", (40, 190, 60)),
    "GLD": ("Gold ETF", (212, 175, 55)),
}
ASSETS = {**COINS, **STOCK_INFO}
RESULT_COLORS = {"won": t.GREEN, "lost": t.RED, "push": t.DIM}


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


def amount_text(amount: float) -> str:
    """Crypto and share amounts: 25,000 DOGE, 18.5 SOL, 0.04120 BTC, 0.00001230 BTC."""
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


def _dashed(draw, start, end, color, dash=8, gap=6, width=1):
    (x0, y0), (x1, y1) = start, end
    length = math.hypot(x1 - x0, y1 - y0)
    position = 0.0
    while length and position < length:
        a, b = position / length, min(position + dash, length) / length
        draw.line([((x0 + (x1 - x0) * a) * S, (y0 + (y1 - y0) * a) * S),
                   ((x0 + (x1 - x0) * b) * S, (y0 + (y1 - y0) * b) * S)], fill=color, width=max(1, int(width * S)))
        position += dash + gap


# ---------- markets ----------

def render_market_card(series: dict[str, list[tuple[float, float]]], paused: set[str] = frozenset(),
                       title: str = "CRYPTO MARKET", subtitle: str = "LIVE PRICES · LAST HOUR · PRESS A COIN BELOW TO BET",
                       paused_label: str = "PAUSED", paused_text: str = "trading is paused on the exchange") -> bytes:
    """One row per coin or stock: price, change over the series (the last hour) and its chart. Paused ones are dimmed."""
    top, row_h = 146, 54
    height = top + 22 + len(series) * row_h + (52 if paused else 30)
    img = t.canvas(W, height)
    glow = t.Glow(img)
    t.header(img, glow, W, title, subtitle.upper(), "LIVE")
    d = ImageDraw.Draw(img)
    for label, x, anchor in (("SYMBOL", 64, "ls"), ("PRICE", 470, "rs"), ("1H", 590, "rs"), ("LAST HOUR", 640, "ls")):
        t.text(d, (x, top), label, 12, t.DIM, anchor=anchor)
    for n, (symbol, points) in enumerate(series.items()):
        y = top + 22 + n * row_h
        if n % 2 == 0:
            t.zebra(img, W, y - 6, row_h - 4)
        off = symbol in paused
        d = ImageDraw.Draw(img)
        d.ellipse((64 * S, (y + 17) * S, 74 * S, (y + 27) * S), fill=(t.OFF if off else ASSETS[symbol][1]) + (255,))
        g = glow.draw
        t.text(g, (86, y + 30), symbol, 22, (t.OFF if off else t.WHITE) + (255,), bold=True)
        t.text(g, (86 + t.width(symbol, 22, True) + 16, y + 30), ASSETS[symbol][0].upper(), 13, t.DIM + (255,))
        if not points:
            t.text(g, (470, y + 30), "no price yet", 14, t.DIM + (255,), anchor="rs")
            continue
        first, last = points[0][1], points[-1][1]
        change = round((last - first) / first * 100, 2) if first else 0.0
        change = change or 0.0  # no "-0.00%"
        color = t.OFF if off else t.GREEN if change >= 0 else t.RED
        t.text(g, (470, y + 30), price_text(last), 24, ((120, 112, 96) if off else t.AMBER) + (255,), bold=True,
               anchor="rs")
        t.text(g, (590, y + 30), paused_label if off else f"{change:+.2f}%", 14 if off else 17, color + (255,),
               bold=True, anchor="rs")
        t.sparkline(g, [p for _, p in points], (640, y + 4, W - 70, y + 34), color)
    if paused:
        t.text(d, (W - 62, height - 46), f"{paused_label}: {paused_text}", 12, t.DIM, anchor="rs")
    glow.apply()
    return t.finish(img, W, height)


# ---------- a crypto bet ----------

def _nice_step(raw: float) -> float:
    """A round step for the price scale: 1, 2, 2.5 or 5 times a power of ten."""
    power = 10 ** math.floor(math.log10(raw))
    return next(m * power for m in (1, 2, 2.5, 5, 10) if raw <= m * power)


def _scale_text(value: float, step: float) -> str:
    power = math.floor(math.log10(step))
    decimals = max(0, -power + (1 if round(step / 10 ** power, 1) == 2.5 else 0))
    return f"{value:,.{decimals}f}"


def _candles(points, start, size):
    """(middle time, open, high, low, close) per `size` seconds; a candle opens at the previous one's close."""
    buckets: dict[int, list[float]] = {}
    for time_, price in points:
        buckets.setdefault(int((time_ - start) // size), []).append(price)
    candles, previous = [], points[0][1] if points else None
    for n in sorted(buckets):
        prices = buckets[n]
        candles.append((start + (n + 0.5) * size, previous, max([previous] + prices), min([previous] + prices),
                        prices[-1]))
        previous = prices[-1]
    return candles


def _price_tag(draw, x, y, value: str, fill, ink):
    w = t.width(value, 13, True) + 16
    draw.rounded_rectangle((x * S, (y - 11) * S, (x + w) * S, (y + 11) * S), radius=4 * S, fill=fill + (255,))
    t.text(draw, (x + w / 2, y), value, 13, ink, bold=True, anchor="mm")


def _bet_chart(img, glow, box, card: BetCard, color):
    """Candles on the screen, a price scale on the right, the minutes around the bet below."""
    left, top, right, bottom = box
    start = card.entry_at - history_minutes(card.minutes) * 60
    end = card.ends_at
    points = [p for p in card.points if start <= p[0] <= max(end, card.now)]
    last = card.close if card.close is not None else (points[-1][1] if points else card.entry)
    prices = [p for _, p in points] + [card.entry, last]
    lo, hi = min(prices), max(prices)
    span = (hi - lo) or card.entry * 0.001 or 1
    lo, hi = lo - span * 0.12, hi + span * 0.12

    def x_at(time_):
        return left + (right - left) * min(1.0, max(0.0, (time_ - start) / (end - start)))

    def y_at(price):
        return bottom - (bottom - top) * (price - lo) / (hi - lo)

    shade = (255, 255, 255, 8) if card.status == "open" else color + (18,)
    t.blend(img, lambda b: b.rectangle((x_at(card.entry_at) * S, top * S, x_at(end) * S, bottom * S), fill=shade))
    d = ImageDraw.Draw(img)

    tick = card.minutes * 60  # minutes before the bet, its start and its end (not clock times: players' zones differ)
    n = -int((card.entry_at - start) // tick)
    while card.entry_at + n * tick <= end + 1:
        time_ = card.entry_at + n * tick
        label = "BET" if n == 0 else "END" if abs(time_ - end) < 1 else f"−{-n * card.minutes}M"
        t.text(d, (x_at(time_), bottom + 22), label, 12, t.WHITE if label in ("BET", "END") else t.DIM, anchor="mm")
        n += 1

    entry_y, last_y = y_at(card.entry), y_at(last)
    tag_y = last_y if abs(last_y - entry_y) >= 24 else entry_y + (24 if last_y >= entry_y else -24)
    step = _nice_step((hi - lo) / 4)
    value = math.ceil(lo / step) * step
    while value <= hi:
        y = y_at(value)
        t.blend(img, lambda b, y=y: b.line((left * S, y * S, right * S, y * S), fill=(255, 255, 255, 14), width=S))
        if abs(y - entry_y) > 22 and abs(y - tag_y) > 22:
            t.text(ImageDraw.Draw(img), (right + 14, y), _scale_text(value, step), 12, t.DIM, anchor="lm")
        value += step

    g = glow.draw
    size = CANDLE_SECONDS.get(card.minutes, 10)
    body = max(2.0, (right - left) * size / (end - start) * 0.68)
    for time_, o, h, low, c in _candles(points, start, size):
        x = x_at(time_)
        fill = (t.GREEN if c >= o else t.RED) + (255,)
        g.line((x * S, y_at(h) * S, x * S, y_at(low) * S), fill=fill, width=max(1, int(1.5 * S)))
        y0, y1 = sorted((y_at(o), y_at(c)))
        g.rectangle(((x - body / 2) * S, y0 * S, (x + body / 2) * S, max(y1, y0 + 1.5) * S), fill=fill)
    _dashed(g, (left, entry_y), (right, entry_y), t.AMBER + (255,))
    if card.status == "open":
        _dashed(g, (x_at(end), top), (x_at(end), bottom), t.WHITE + (150,))
    _price_tag(g, right + 6, entry_y, price_text(card.entry)[1:], t.AMBER, (20, 14, 4))
    _price_tag(g, right + 6, tag_y, price_text(last)[1:], color, (6, 20, 14))
    return last


def render_bet_card(card: BetCard) -> bytes:
    height = 640
    img = t.canvas(W, height)
    glow = t.Glow(img)
    name = COINS[card.coin][0]
    direction = "UP" if card.up else "DOWN"
    status, status_color = ("LIVE", t.RED) if card.status == "open" else ("FINISHED", (160, 170, 166))
    t.header(img, glow, W, f"{card.coin}/USDT · {name.upper()}",
             f"{card.minutes} MIN BET · {direction} · {card.bet:,} · PAYS {card.payout_if_won:,}", status, status_color)
    last_seen = card.close if card.close is not None else (card.points[-1][1] if card.points else card.entry)
    if card.status == "open":  # is the bet winning right now?
        color = t.DIM if last_seen == card.entry else t.GREEN if (last_seen > card.entry) == card.up else t.RED
    else:
        color = RESULT_COLORS[card.status]
    last = _bet_chart(img, glow, (62, 150, W - 150, 432), card, color)

    d = ImageDraw.Draw(img)
    d.line((62 * S, 478 * S, (W - 62) * S, 478 * S), fill=t.DIM + (90,), width=S)
    change = (last - card.entry) / card.entry * 100 if card.entry else 0.0
    move = t.GREEN if change > 0 else t.RED if change < 0 else t.DIM
    g = glow.draw
    t.text(d, (62, 508), "ENTRY", 12, t.DIM)
    t.text(g, (62, 540), price_text(card.entry), 24, t.AMBER + (255,), bold=True)
    t.text(d, (300, 508), "NOW" if card.status == "open" else "CLOSE", 12, t.DIM)
    t.text(g, (300, 540), price_text(last), 24, t.AMBER + (255,), bold=True)
    change_text = f"{change:+.3f}%"
    t.text(g, (300, 566), change_text, 14, move + (255,), bold=True)
    if change:
        t.arrow(g, 300 + t.width(change_text, 14, True) + 12, 561, 10, change > 0, move + (255,))

    if card.status == "open":
        left = max(0, int(card.ends_at - card.now))
        t.text(d, (W - 62, 508), "TIME LEFT", 12, t.DIM, anchor="rs")
        t.text(glow.strong, (W - 62, 548), f"{left // 60}:{left % 60:02d}", 38, t.AMBER + (255,), bold=True,
               anchor="rs")
        if card.crowd:
            up, down = card.crowd
            share = up / (up + down)
            bar_left, bar_right, y = 600, W - 62, 584
            leader = f"{share:.0%} BET UP" if share >= 0.5 else f"{1 - share:.0%} BET DOWN"
            t.text(d, (bar_left, y - 8), f"{leader} ON {card.coin} TODAY", 11, t.DIM)
            g.rectangle((bar_left * S, y * S, bar_right * S, (y + 6) * S), fill=t.RED + (255,))
            if share:
                g.rectangle((bar_left * S, y * S, (bar_left + max(6, (bar_right - bar_left) * share)) * S,
                             (y + 6) * S), fill=t.GREEN + (255,))
    else:
        big = {"won": f"WIN +{card.winnings:,}", "lost": f"LOSS −{card.winnings:,}", "push": "PUSH"}[card.status]
        t.text(glow.strong, (W - 62, 548), big, 44, RESULT_COLORS[card.status] + (255,), bold=True, anchor="rs")
        under = "PRICE DIDN'T MOVE: BET RETURNED" if card.status == "push" else ""
        if card.balance is not None:
            under = (under + " · " if under else "") + f"BALANCE {card.balance:,}"
        t.text(d, (W - 62, 576), under, 13, t.DIM, anchor="rs")
    glow.apply()
    return t.finish(img, W, height)


# ---------- the portfolio ----------

CASH = (205, 203, 218)
WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


@dataclass
class Holding:
    coin: str
    amount: float
    avg_price: float
    cost: float               # bot coins paid for it, fees included
    price: float | None       # now; None if there is no price for it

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


def _week_chart(img, glow, box, card: PortfolioCard, worth: int):
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(img)
    start = card.now - 7 * 86400
    t.text(d, (x0, y0 - 16), "LAST 7 DAYS", 12, t.DIM)
    for n in range(8):
        x = x0 + (x1 - x0) * n / 7
        t.blend(img, lambda b, x=x: b.line((x * S, y0 * S, x * S, y1 * S), fill=(255, 255, 255, 12), width=S))
        label = "NOW" if n == 7 else WEEKDAYS[int(((start + n * 86400) // 86400 + 3) % 7)]  # 1 Jan 1970: a Thursday
        t.text(ImageDraw.Draw(img), (x, y1 + 18), label, 11, t.DIM, anchor="mm")
    points = [(when, w) for when, w in card.history if when >= start] + [(card.now, worth)]
    if len(points) < 3:
        t.text(ImageDraw.Draw(img), ((x0 + x1) / 2, (y0 + y1) / 2), "THE CHART FILLS IN HOUR BY HOUR", 13, t.DIM,
               anchor="mm")
        return
    values = [w for _, w in points]
    change = values[-1] - values[0]
    color = t.GREEN if change >= 0 else t.RED
    lo, hi = min(values), max(values)
    pad = (hi - lo) * 0.08 or max(1, hi * 0.01)
    lo, hi = lo - pad, hi + pad
    line = [((x0 + (x1 - x0) * (when - start) / (card.now - start)) * S, (y1 - (y1 - y0) * (w - lo) / (hi - lo)) * S)
            for when, w in points]
    glow.draw.line(line, fill=color + (255,), width=2 * S, joint="curve")
    percent = f" ({change / values[0] * 100:+.1f}%)" if values[0] else ""
    t.text(glow.draw, (x1, y0 - 16), f"{signed(change)}{percent}", 13, color + (255,), bold=True, anchor="rs")


def render_portfolio_card(card: PortfolioCard) -> bytes:
    holdings = card.holdings
    value = sum(h.value for h in holdings)
    cost = sum(h.cost for h in holdings)
    worth = card.balance + int(value)
    head = 372
    height = (head + 22 + len(holdings) * 62 + 40) if holdings else 420
    img = t.canvas(W, height)
    glow = t.Glow(img)
    coins = sum(h.coin not in STOCK_INFO for h in holdings)
    stocks = len(holdings) - coins
    parts = [f"{n} {word}{'S' if n != 1 else ''}" for n, word in ((coins, "COIN"), (stocks, "STOCK")) if n]
    t.header(img, glow, W, "PORTFOLIO", f"{' · '.join(parts) or 'NOTHING YET'} · LIVE PRICES", name=card.name)
    d = ImageDraw.Draw(img)
    t.text(d, (62, 160), "NET WORTH", 12, t.DIM)
    t.text(glow.strong, (60, 214), f"{worth:,}", 50, t.AMBER + (255,), bold=True)
    if holdings:
        profit = round(value - cost)
        color = t.GREEN if profit >= 0 else t.RED
        percent = f" ({profit / cost * 100:+.1f}%)" if cost else ""
        t.arrow(glow.draw, 68, 241, 11, profit >= 0, color + (255,))
        t.text(glow.draw, (82, 246), f"{signed(profit)}{percent} ON INVESTMENTS", 15, color + (255,), bold=True)
    t.text(d, (62, 274), f"CASH {card.balance:,} · INVESTED {int(value):,}", 13, t.DIM)
    _week_chart(img, glow, (470, 176, W - 62, 272), card, worth)

    if not holdings:
        d = ImageDraw.Draw(img)
        t.text(d, (62, 340), "NOTHING YET. PRESS BUY, OR USE /CRYPTO BUY OR /STOCKS BUY:", 14, t.WHITE)
        t.text(d, (62, 366), f"IT ALL FOLLOWS THE REAL PRICE · 1 COIN = $1 · {CRYPTO_TRADE_FEE:.0%} FEE A TRADE", 14,
               t.DIM)
        glow.apply()
        return t.finish(img, W, height)

    # where the money is: a bar split by asset, and a legend under it
    top = 318
    parts = [(h.coin, h.value) for h in holdings] + [("CASH", max(card.balance, 0))]
    parts = [(name, part) for name, part in parts if part > 0] or [("CASH", 0)]  # no "CASH 0%"
    total = sum(part for _, part in parts) or 1
    x = 62
    d = ImageDraw.Draw(img)
    for n, (name, part) in enumerate(parts):
        w = (W - 124) * part / total
        gap = 3 if n < len(parts) - 1 and w > 6 else 0  # a sliver gets no gap, or it would end before it starts
        if w >= 1:
            d.rectangle((x * S, top * S, (x + w - gap) * S, (top + 8) * S),
                        fill=(CASH if name == "CASH" else ASSETS.get(name, ("", t.DIM))[1]) + (255,))
        x += w
    x = 62
    for name, part in parts:
        share = part / total
        label = f"{name} {'<1%' if 0 < share < 0.005 else f'{share:.0%}'}"
        if x + t.width(label, 11) + 16 > W - 62:
            break
        d.rectangle((x * S, (top + 22) * S, (x + 8) * S, (top + 30) * S),
                    fill=(CASH if name == "CASH" else ASSETS.get(name, ("", t.DIM))[1]) + (255,))
        t.text(d, (x + 14, top + 30), label, 11, t.DIM)
        x += t.width(label, 11) + 30

    for label, cx, anchor in (("ASSET", 64, "ls"), ("HOLDING", 330, "rs"), ("AVG BUY", 490, "rs"), ("PRICE", 650, "rs"),
                              ("VALUE", 800, "rs"), ("P/L", W - 64, "rs")):
        t.text(d, (cx, head), label, 12, t.DIM, anchor=anchor)
    g = glow.draw
    for n, h in enumerate(holdings):
        y = head + 22 + n * 62
        if n % 2 == 0:
            t.zebra(img, W, y - 6, 58)
        d = ImageDraw.Draw(img)
        d.ellipse((64 * S, (y + 18) * S, 74 * S, (y + 28) * S), fill=ASSETS.get(h.coin, ("", t.DIM))[1] + (255,))
        t.text(g, (86, y + 30), h.coin, 21, t.WHITE + (255,), bold=True)
        t.text(d, (86, y + 46), "STOCK" if h.coin in STOCK_INFO else "CRYPTO", 10, t.DIM)
        t.text(g, (330, y + 30), amount_text(h.amount), 17, t.WHITE + (255,), anchor="rs")
        t.text(d, (490, y + 30), price_text(h.avg_price), 15, t.DIM, anchor="rs")
        t.text(g, (650, y + 30), price_text(h.price) if h.price is not None else "—", 17, t.AMBER + (255,), bold=True,
               anchor="rs")
        t.text(g, (800, y + 30), f"{int(h.value):,}", 18, t.WHITE + (255,), bold=True, anchor="rs")
        gain = round(h.value - h.cost)
        color = t.GREEN if gain >= 0 else t.RED
        t.text(g, (W - 64, y + 24), f"{gain / h.cost * 100:+.1f}%" if h.cost else "", 17, color + (255,), bold=True,
               anchor="rs")
        t.text(g, (W - 64, y + 44), signed(gain), 12, color + (255,), anchor="rs")
    glow.apply()
    return t.finish(img, W, height)


# ---------- a buy or a sell: a paper ticket on the table ----------

PAPER, INK, FADED = (247, 243, 232), (38, 36, 44), (110, 106, 112)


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
    points: list[tuple[float, float]] = field(default_factory=list)  # the last hour, for the printed chart
    number: int | None = None       # the trade's id, printed as the ticket number
    at: float | None = None         # when, for the timestamp (now if None)


@lru_cache(maxsize=4)
def _felt(w: int, h: int) -> Image.Image:
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        k = y / h
        d.line([(0, y), (w, y)], fill=(int(16 + 6 * (1 - k)), int(64 - 22 * k), int(44 - 14 * k), 255))
    noise = Image.effect_noise((w, h), 22).point(lambda v: abs(v - 128) // 5)
    img.alpha_composite(Image.merge("RGBA", [Image.new("L", (w, h), 0)] * 3 + [noise]))
    vignette = Image.radial_gradient("L").resize((w, h)).point(lambda v: min(255, max(0, v - 60)) * 3 // 4)
    shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    shade.putalpha(vignette)
    img.alpha_composite(shade)
    return img


@lru_cache(maxsize=4)
def _stamp(word: str, color: tuple[int, int, int]) -> Image.Image:
    stamp = Image.new("RGBA", (240 * S, 90 * S))
    sd = ImageDraw.Draw(stamp)
    sd.rounded_rectangle((4 * S, 4 * S, 236 * S, 86 * S), radius=10 * S, outline=color + (255,), width=5 * S)
    sd.text((120 * S, 46 * S), word, font=_font(38, "ExtraBold"), fill=color + (255,), anchor="mm")
    grain = Image.effect_noise(stamp.size, 90).point(lambda v: 255 if v > 95 else 0)  # worn rubber
    stamp.putalpha(Image.composite(stamp.getchannel("A").point(lambda a: a * 200 // 255), Image.new("L", stamp.size, 0),
                                   grain))
    stamp = stamp.resize((stamp.width * 4 // 5, stamp.height * 4 // 5), Image.LANCZOS)  # clear of the first line
    return stamp.rotate(14, expand=True, resample=Image.BICUBIC)


def render_trade_card(card: TradeCard) -> bytes:
    """The receipt of a buy or a sell, printed like a till's ticket."""
    stock = card.coin in STOCK_INFO
    name = ASSETS.get(card.coin, (card.coin,))[0]
    what = "SHARES" if stock else "AMOUNT"
    fee = f"FEE {CRYPTO_TRADE_FEE:.0%}"
    if card.side == "buy":
        lines = [("BUY", f"{card.coin}  {name}", True), ("PRICE", price_text(card.price), False),
                 (what, amount_text(card.amount), False), ("SPENT", f"{card.coins:,}", False), (fee, f"{card.fee:,}", False),
                 None, ("YOU HOLD", f"{amount_text(card.held)} {card.coin}", False), ("BALANCE", f"{card.balance:,}", True)]
        stamp = _stamp("BOUGHT", (32, 150, 80))
    else:
        profit = card.profit or 0
        paid = card.coins - profit
        percent = f" ({profit / paid * 100:+.1f}%)" if paid > 0 else ""
        lines = [("SELL", f"{card.coin}  {name}", True), (what, amount_text(card.amount), False)]
        if card.avg_price:
            lines.append(("BOUGHT AT", price_text(card.avg_price), False))
        lines += [("SOLD AT", price_text(card.price), False), (fee, f"{card.fee:,}", False),
                  ("RECEIVED", f"{card.coins:,}", False), ("PROFIT", f"{signed(profit)}{percent}", True), None]
        if card.held > 0:
            lines.append(("LEFT", f"{amount_text(card.held)} {card.coin}", False))
        lines.append(("BALANCE", f"{card.balance:,}", True))
        stamp = _stamp("SOLD", (32, 150, 80) if profit >= 0 else (190, 40, 40))

    tw, pad = 500, 34
    body_top = 204
    th = body_top + sum(16 if line is None else 26 for line in lines) + 78
    height = th + 80
    paper = Image.new("RGBA", (tw * S, th * S), PAPER + (255,))
    noise = Image.effect_noise(paper.size, 14).point(lambda v: abs(v - 128) // 4)
    paper.alpha_composite(Image.merge("RGBA", [Image.new("L", paper.size, 90)] * 3 + [noise]))
    d = ImageDraw.Draw(paper)

    def rule(y):
        x = pad
        while x < tw - pad:
            d.line((x * S, y * S, (x + 6) * S, y * S), fill=INK + (255,), width=S)
            x += 10

    t.text(d, (tw / 2, 52), "BANKROLL EXCHANGE", 22, INK, bold=True, anchor="ms")
    number = f"#{card.number:06d}" if card.number is not None else ""
    t.text(d, (tw / 2, 76), f"trade ticket {number}".strip(), 14, FADED, anchor="ms")
    rule(90)
    prices = [p for _, p in card.points]
    if len(prices) >= 2:  # the last hour, printed in dots like an old printer
        lo, hi = min(prices), max(prices)
        step = max(1, len(prices) // 60)
        sampled = prices[::step]
        for i, price in enumerate(sampled):
            x = pad + (tw - 2 * pad) * i / (len(sampled) - 1)
            y = 160 - 56 * (price - lo) / ((hi - lo) or 1)
            for yy in range(int(y) + 6, 161, 6):
                d.ellipse(((x - 0.8) * S, (yy - 0.8) * S, (x + 0.8) * S, (yy + 0.8) * S), fill=INK + (90,))
            d.ellipse(((x - 1.6) * S, (y - 1.6) * S, (x + 1.6) * S, (y + 1.6) * S), fill=INK + (255,))
        t.text(d, (tw - pad, 178), f"{card.coin} · last hour", 12, FADED, anchor="rs")
    else:
        t.text(d, (tw / 2, 140), "no chart yet", 13, FADED, anchor="mm")
    rule(190)
    y = body_top
    for line in lines:
        if line is None:
            rule(y + 2)
            y += 16
            continue
        label, value, bold = line
        size = 19 if bold and line is lines[0] else 17
        t.text(d, (pad, y + 16), label, size, INK, bold=bold)
        t.text(d, (tw - pad, y + 16), value, size, INK, bold=bold, anchor="rs")
        # dot leaders, like a till's: they carry the eye along the row even with the ticket lying crooked
        start = pad + t.width(label, size, bold) + 8
        stop = tw - pad - t.width(value, size, bold) - 8
        x = start
        while x <= stop:
            d.ellipse(((x - 0.9) * S, (y + 13.1) * S, (x + 0.9) * S, (y + 14.9) * S), fill=FADED + (150,))
            x += 7
        y += 26
    rule(y + 8)
    when = datetime.fromtimestamp(card.at, timezone.utc) if card.at else datetime.now(timezone.utc)
    t.text(d, (pad, y + 40), when.strftime("%Y-%m-%d  %H:%M UTC"), 13, FADED)
    rng = random.Random(card.number or 0)  # the same ticket always gets the same barcode
    bx = tw - pad
    for _ in range(46):
        bar = rng.choice([1, 1, 2, 3])
        bx -= bar + 1
        d.rectangle((bx * S, (y + 26) * S, (bx + bar) * S, (y + 46) * S), fill=INK + (255,))

    mask = Image.new("L", paper.size, 255)  # torn top and bottom edges
    md = ImageDraw.Draw(mask)
    for x in range(0, tw, 10):
        md.polygon([(x * S, 0), ((x + 5) * S, 6 * S), ((x + 10) * S, 0)], fill=0)
        md.polygon([(x * S, th * S), ((x + 5) * S, (th - 6) * S), ((x + 10) * S, th * S)], fill=0)
    paper.putalpha(mask)
    paper.alpha_composite(stamp, (int((tw - 236) * S), int(86 * S)))

    # A ticket dropped on the table lies a little crooked, the same ticket always the same way. Kept under
    # 1.2°: across the ticket's width more turns a value on the right into the next row's.
    tilt = random.Random(f"tilt{card.number}")
    angle = tilt.uniform(0.5, 1.2) * tilt.choice((-1, 1))
    paper = paper.rotate(angle, expand=True, resample=Image.BICUBIC)
    height += 30  # room for the corners that the turn moves out
    img = _felt(W * S, height * S).copy()
    x0, y0 = (W * S - paper.width) // 2, (height * S - paper.height) // 2
    shadow = Image.new("RGBA", img.size)
    shadow.paste((0, 0, 0, 140), (x0 + 8 * S, y0 + 12 * S), paper.getchannel("A"))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10 * S)))
    img.alpha_composite(paper, (x0, y0))
    return t.finish(img, W, height, sheen=False)
