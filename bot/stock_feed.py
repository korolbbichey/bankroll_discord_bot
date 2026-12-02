"""
Live stock prices for the portfolio, from Kraken's public market data for tokenized stocks (xStocks, no key).

A token like NVDAx follows the real share and trades around the clock on most days, but often minutes pass
without a trade, so the last trade can be stale (it was 0.5% off for AMZN). The quotes, though, are kept up
to date by market makers even when nobody trades, so a stock's price here is the middle of the best bid and
ask. Whether a stock can be traded right now is decided by its quotes, not a calendar: the pair must be
online, the spread narrow and the quotes must have moved lately. That covers weekends, US holidays, trading
halts and Kraken's maintenance alike.
"""

import logging
import time

import aiohttp

from .config import STOCKS
from .crypto_feed import PriceFeed

logger = logging.getLogger(__name__)

API = "https://api.kraken.com/0/public"
POLL_SECONDS = 10      # one request for every stock; Kraken allows about one public request a second
MAX_SPREAD = 0.005     # wider than 0.5% of the price and the quote doesn't count
QUIET_SECONDS = 10 * 60  # quotes that haven't moved for this long: the market is closed


def pair(stock: str) -> str:
    return f"{stock}xUSD"


async def fetch_quotes(session: aiohttp.ClientSession, stocks: list[str]) -> dict[str, float]:
    """The middle of the best bid and ask of every stock whose spread is narrow enough."""
    params = {"asset_class": "tokenized_asset", "pair": ",".join(pair(stock) for stock in stocks)}
    async with session.get(f"{API}/Ticker", params=params) as reply:
        reply.raise_for_status()
        data = await reply.json(content_type=None)
    if data.get("error"):
        raise RuntimeError(", ".join(data["error"]))
    quotes = {}
    for stock in stocks:
        row = data["result"].get(pair(stock))
        if not row:
            continue
        bid, ask = float(row["b"][0]), float(row["a"][0])
        if bid <= 0 or ask < bid:
            continue
        mid = (bid + ask) / 2
        if (ask - bid) / mid <= MAX_SPREAD:
            quotes[stock] = round(mid, 4)
    return quotes


async def fetch_online(session: aiohttp.ClientSession, stocks: list[str]) -> set[str]:
    """The stocks whose pair Kraken has open for trading."""
    params = {"aclass_base": "tokenized_asset"}
    async with session.get(f"{API}/AssetPairs", params=params) as reply:
        reply.raise_for_status()
        data = await reply.json(content_type=None)
    if data.get("error"):
        raise RuntimeError(", ".join(data["error"]))
    online = {row.get("wsname") for row in data["result"].values() if row.get("status") == "online"}
    return {stock for stock in stocks if f"{stock}x/USD" in online}


async def fetch_minutes(session: aiohttp.ClientSession, stock: str) -> list[tuple[float, float]]:
    """The last hour as 1-minute closes (trades), for the market card right after a restart."""
    params = {"asset_class": "tokenized_asset", "pair": pair(stock), "interval": 1}
    async with session.get(f"{API}/OHLC", params=params) as reply:
        reply.raise_for_status()
        data = await reply.json(content_type=None)
    if data.get("error"):
        raise RuntimeError(", ".join(data["error"]))
    rows = next(rows for key, rows in data["result"].items() if key != "last")
    now = time.time()
    return [(float(row[0]) + 60, float(row[4])) for row in rows if float(row[0]) + 60 <= now][-60:]


class StockFeed(PriceFeed):
    name = "stocks"
    poll_seconds = POLL_SECONDS

    def __init__(self, stocks: list[str] | None = None):
        super().__init__(stocks if stocks is not None else STOCKS)
        self.last_quotes: dict[str, float] = {}
        self.quote_moved_at: dict[str, float] = {}  # only live quotes count, never the trades of the history

    async def fetch_prices(self, session) -> dict[str, float]:
        quotes = await fetch_quotes(session, self.coins)
        self.note_quotes(quotes, time.time())
        return quotes

    def note_quotes(self, quotes: dict[str, float], at: float):
        """Remember when each quote last moved. The first quote after a start is no sign of a live market."""
        for stock, quote in quotes.items():
            if stock in self.last_quotes and self.last_quotes[stock] != quote:
                self.quote_moved_at[stock] = at
            self.last_quotes[stock] = quote

    async def fetch_trading(self, session) -> set[str]:
        return await fetch_online(session, self.coins)

    async def fetch_history(self, session, coin: str) -> list[tuple[float, float]]:
        return await fetch_minutes(session, coin)

    def is_open(self, stock: str, now: float | None = None) -> bool:
        """Online, a narrow spread in the latest polls and quotes that moved within QUIET_SECONDS."""
        now = now or time.time()
        latest = self.latest(stock)
        moved = self.quote_moved_at.get(stock)
        return (stock in self.trading and latest is not None and now - latest[0] <= 3 * POLL_SECONDS
                and moved is not None and now - moved <= QUIET_SECONDS)

    def is_trading(self, coin: str) -> bool:
        return self.is_open(coin)


feed = StockFeed()
