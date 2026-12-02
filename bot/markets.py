"""
Both markets of the portfolio in one place: crypto (crypto_feed, Binance) and stocks (stock_feed, Kraken).
A symbol is either a coin or a stock, never both, so holdings and trades just store the symbol.
"""

from . import crypto_feed, stock_feed
from .config import CRYPTO_COINS, STOCKS

SYMBOLS = CRYPTO_COINS + STOCKS


def is_stock(symbol: str) -> bool:
    return symbol in STOCKS


def feed_for(symbol: str) -> crypto_feed.PriceFeed | None:
    if symbol in CRYPTO_COINS:
        return crypto_feed.feed
    if symbol in STOCKS:
        return stock_feed.feed
    return None


def prices() -> dict[str, float]:
    """Every symbol's last known price, to value portfolios and rank players by net worth."""
    return {**crypto_feed.feed.prices(), **stock_feed.feed.prices()}
