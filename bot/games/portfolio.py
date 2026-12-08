"""
Holding real crypto and stocks: /crypto buy and sell, /stocks buy and sell, /portfolio.

Coins and stocks are bought and sold at their real price (Binance for crypto, Kraken's xStocks for stocks, see
bot/markets.py), 1 bot coin = $1, with a CRYPTO_TRADE_FEE on every buy and sell (see config for why). Like a
bet's entry, a trade's price is the first price seen *after* the command, so a faster price elsewhere doesn't
help. Trades only happen while prices are fresh and the market is open (for stocks: live quotes).
Every hour the net worth of everyone holding anything is saved for the portfolio's 7-day chart.
"""

import asyncio
import io
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands

from ..config import CRYPTO_MIN_TRADE, CRYPTO_TRADE_FEE, MAX_BET, STOCKS
from ..crypto_card import (ASSETS, Holding, PortfolioCard, TradeCard, amount_text, price_text, render_market_card,
                           render_portfolio_card, render_trade_card)
from .. import crypto_feed, markets, quests, stock_feed
from ..database import (buy_crypto, get_balance, get_holdings, get_worth_history, record_worths, sell_crypto)
from ..progression import record_quest_event, send_notice
from ..utils import DRAW_SLOTS, Bet, InvalidBet, display_name, fmt, parse_bet

logger = logging.getLogger(__name__)

PRICE_WAIT = 20  # seconds to wait for the trade's price before giving up (nothing is taken)
UNAVAILABLE = "📉 Prices aren't available right now, so nothing was bought or sold. Try again in a minute."


def can_trade(symbol: str) -> str | None:
    """Why this coin or stock can't be traded right now, or None."""
    feed = markets.feed_for(symbol)
    if feed is None:
        return f"❌ {symbol} can't be traded anymore."
    if not feed.is_fresh():
        return UNAVAILABLE
    if not feed.is_trading(symbol):
        if markets.is_stock(symbol):
            return (f"📴 The {symbol} market is closed right now (its quotes aren't live: a weekend, a US holiday "
                    "or a pause). You can still see it in `/portfolio`. Try again later.")
        return f"⏸️ Trading of {symbol} is paused on the exchange right now. Try another coin or come back later."
    return None


def last_hour(symbol: str) -> list[tuple[float, float]]:
    """The symbol's prices over the last hour, for the chart printed on a trade's ticket."""
    feed = markets.feed_for(symbol)
    return feed.since(symbol, time.time() - 3600) if feed else []


async def send_card(interaction: discord.Interaction, render, card, fallback: str, view=None, by: str | None = None):
    """by: a line above the card naming who it's for (a trade from a shared button doesn't show who pressed it)."""
    try:
        async with DRAW_SLOTS:
            png = await asyncio.to_thread(render, card)
    except Exception:
        logger.exception("Failed to draw a portfolio card, sending text instead")
        await interaction.edit_original_response(content=f"{by}\n{fallback}" if by else fallback, view=view,
                                                 allowed_mentions=discord.AllowedMentions.none())
        return
    await interaction.edit_original_response(content=by, view=view, allowed_mentions=discord.AllowedMentions.none(),
                                             attachments=[discord.File(io.BytesIO(png), filename="portfolio.png")])


async def buy(interaction: discord.Interaction, coin: str, coins: int):
    user_id = interaction.user.id
    problem = can_trade(coin)
    if problem is None and coins < CRYPTO_MIN_TRADE:
        problem = f"❌ The smallest buy is {fmt(CRYPTO_MIN_TRADE)} coins."
    if problem is None and coins > MAX_BET:
        problem = f"❌ The biggest buy is {fmt(MAX_BET)} coins at a time."
    if problem is None and coins > get_balance(user_id):
        problem = f"❌ You don't have enough coins for that (balance: {fmt(get_balance(user_id))})."
    if problem:
        await interaction.response.send_message(problem, ephemeral=True)
        return
    await interaction.response.defer(thinking=True)
    point = await markets.feed_for(coin).price_after(coin, time.time(), PRICE_WAIT)
    if point is None:
        await interaction.edit_original_response(content=UNAVAILABLE)
        return
    trade = buy_crypto(user_id, coin, coins, point[1])
    if trade == "no_coins":
        await interaction.edit_original_response(content="❌ You don't have enough coins for that anymore.")
        return
    card = TradeCard("buy", coin, trade.amount, trade.price, trade.coins, trade.fee, trade.held, trade.balance,
                     points=last_hour(coin), number=trade.id)
    await send_card(interaction, render_trade_card, card,
                    f"🪙 Bought **{amount_text(trade.amount)} {coin}** at {price_text(trade.price)} for "
                    f"{fmt(trade.coins)} (fee {fmt(trade.fee)}). 💰 Balance: **{fmt(trade.balance)}**",
                    portfolio_view(), by=f"🧾 {interaction.user.mention} bought **{coin}**")
    await send_notice(interaction, record_quest_event(user_id, quests.TRADE))


def parse_sell(text: str) -> tuple[str, int]:
    """'all', 'half' or a number of bot coins' worth to sell ('500', '2.5k'). Raises InvalidBet."""
    value = text.strip().lower()
    if value in ("all", "half"):
        return value, 0
    coins = parse_bet(value, 0)
    if coins <= 0:
        raise InvalidBet("❌ Sell `all`, `half` or a number of coins' worth, like `500`.")
    return "coins", coins


async def sell(interaction: discord.Interaction, coin: str, how: str):
    user_id = interaction.user.id
    try:
        kind, coins = parse_sell(how)
    except InvalidBet as error:
        await interaction.response.send_message(str(error), ephemeral=True)
        return
    held = {row[0]: row for row in get_holdings(user_id)}
    problem = None if coin in held else f"❌ You don't have any {coin}. `/portfolio` shows what you have."
    if problem is None:
        problem = can_trade(coin)
    if problem:
        await interaction.response.send_message(problem, ephemeral=True)
        return
    await interaction.response.defer(thinking=True)
    point = await markets.feed_for(coin).price_after(coin, time.time(), PRICE_WAIT)
    if point is None:
        await interaction.edit_original_response(content=UNAVAILABLE)
        return
    price = point[1]
    _, amount, avg_price, _ = held[coin]
    sold = None if kind == "all" else amount / 2 if kind == "half" else coins / price
    trade = sell_crypto(user_id, coin, sold, price)
    if trade == "none":
        await interaction.edit_original_response(content=f"❌ You don't have any {coin} anymore.")
        return
    card = TradeCard("sell", coin, trade.amount, trade.price, trade.coins, trade.fee, trade.held, trade.balance,
                     trade.profit, avg_price, points=last_hour(coin), number=trade.id)
    await send_card(interaction, render_trade_card, card,
                    f"🪙 Sold **{amount_text(trade.amount)} {coin}** at {price_text(trade.price)} for "
                    f"{fmt(trade.coins)} (fee {fmt(trade.fee)}), {'+' if trade.profit >= 0 else ''}{fmt(trade.profit)} "
                    f"profit. 💰 Balance: **{fmt(trade.balance)}**", portfolio_view(),
                    by=f"🧾 {interaction.user.mention} sold **{coin}**")


# ---------- /portfolio ----------

def portfolio_card(user: discord.abc.User) -> PortfolioCard:
    prices = markets.prices()
    now = time.time()
    holdings = [Holding(coin, amount, avg_price, cost, prices.get(coin))
                for coin, amount, avg_price, cost in get_holdings(user.id)]
    since = datetime.fromtimestamp(now, timezone.utc) - timedelta(days=7)
    history = [(at.timestamp(), worth) for at, worth in get_worth_history(user.id, since)]
    return PortfolioCard(display_name(user), get_balance(user.id), holdings, history, now)


def portfolio_text(card: PortfolioCard) -> str:
    lines = [f"**{card.name}'s portfolio** · 💰 Cash {fmt(card.balance)}"]
    for h in card.holdings:
        lines.append(f"**{h.coin}** {amount_text(h.amount)} · worth {fmt(int(h.value))} · paid {fmt(round(h.cost))}")
    return "\n".join(lines) if card.holdings else lines[0] + "\nNothing yet. Buy with `/crypto buy` or `/stocks buy`."


def asset_option(symbol: str) -> discord.SelectOption:
    name = ASSETS[symbol][0]
    return discord.SelectOption(label=f"{symbol} · {name}", value=symbol,
                                description="Stock" if markets.is_stock(symbol) else "Crypto")


class TradeForm(discord.ui.Modal):
    """Buy: any coin or stock and the coins to spend. Sell: one the player holds and how much of it."""

    def __init__(self, side: str, symbols: list[str], balance: int):
        super().__init__(title="Buy" if side == "buy" else "Sell")
        self.side = side
        self.coin = discord.ui.Select(options=[asset_option(s) for s in symbols if s in ASSETS][:25])
        self.amount = discord.ui.TextInput(placeholder="500, 2.5k, all or half", max_length=20,
                                           default="all" if side == "sell" else None)
        fee = f"{CRYPTO_TRADE_FEE:.0%} fee"
        self.add_item(discord.ui.Label(text="Coin or stock", component=self.coin))
        self.add_item(discord.ui.Label(
            text="Coins to spend" if side == "buy" else "How much to sell",
            description=f"Balance {fmt(balance)} · {fee}" if side == "buy"
            else f"all, half, or the coins' worth to sell · {fee}",
            component=self.amount))

    async def on_submit(self, interaction: discord.Interaction):
        coin = self.coin.values[0]
        if self.side == "sell":
            await sell(interaction, coin, self.amount.value)
            return
        try:
            coins = parse_bet(self.amount.value, get_balance(interaction.user.id))
        except InvalidBet as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await buy(interaction, coin, coins)


class TradeButton(discord.ui.DynamicItem[discord.ui.Button], template=r"portfolio:(?P<side>buy|sell)"):
    """Buy and Sell under a portfolio or a trade. Whoever presses trades for themselves."""

    def __init__(self, side: str):
        self.side = side
        super().__init__(discord.ui.Button(
            label="Buy" if side == "buy" else "Sell", custom_id=f"portfolio:{side}",
            style=discord.ButtonStyle.success if side == "buy" else discord.ButtonStyle.secondary))

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str]):
        return cls(match["side"])

    async def callback(self, interaction: discord.Interaction):
        user_id = interaction.user.id
        if self.side == "buy":
            symbols = list(markets.SYMBOLS)
        else:
            symbols = [row[0] for row in get_holdings(user_id)]
            if not symbols:
                await interaction.response.send_message("You don't have anything to sell. Press **Buy** first.",
                                                        ephemeral=True)
                return
        await interaction.response.send_modal(TradeForm(self.side, symbols, get_balance(user_id)))


class AssetForm(discord.ui.Modal):
    """The form behind a stock's button in /stocks market: buy or sell that one stock."""

    def __init__(self, symbol: str, balance: int, held: bool):
        super().__init__(title=f"{symbol} · {ASSETS[symbol][0]}"[:45])
        self.symbol = symbol
        self.action = discord.ui.Select(options=[
            discord.SelectOption(label="Buy", value="buy", emoji="🟢", default=True,
                                 description=f"Spend coins on {symbol}")]
            + ([discord.SelectOption(label="Sell", value="sell", emoji="🔴",
                                     description=f"Sell {symbol} you hold")] if held else []))
        self.amount = discord.ui.TextInput(placeholder="500, 2.5k, all or half", max_length=20)
        self.add_item(discord.ui.Label(text="Buy or sell", component=self.action))
        self.add_item(discord.ui.Label(
            text="How much", description=f"Balance {fmt(balance)} · {CRYPTO_TRADE_FEE:.0%} fee · selling: all, half "
                                         "or the coins' worth", component=self.amount))

    async def on_submit(self, interaction: discord.Interaction):
        if self.action.values[0] == "sell":
            await sell(interaction, self.symbol, self.amount.value)
            return
        try:
            coins = parse_bet(self.amount.value, get_balance(interaction.user.id))
        except InvalidBet as error:
            await interaction.response.send_message(str(error), ephemeral=True)
            return
        await buy(interaction, self.symbol, coins)


class StockButton(discord.ui.DynamicItem[discord.ui.Button], template=r"stocks:pick:(?P<symbol>[A-Z0-9.]+)"):
    """A stock's button under /stocks market: it opens the buy/sell form for that stock."""

    def __init__(self, symbol: str, row: int | None = None, disabled: bool = False):
        self.symbol = symbol
        super().__init__(discord.ui.Button(label=symbol, style=discord.ButtonStyle.secondary, disabled=disabled,
                                           custom_id=f"stocks:pick:{symbol}"), row=row)

    @classmethod
    async def from_custom_id(cls, interaction, item, match: re.Match[str]):
        return cls(match["symbol"])

    async def callback(self, interaction: discord.Interaction):
        problem = can_trade(self.symbol)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        user_id = interaction.user.id
        held = any(row[0] == self.symbol for row in get_holdings(user_id))
        await interaction.response.send_modal(AssetForm(self.symbol, get_balance(user_id), held))


def stock_market_view(stocks: list[str], closed: set[str]) -> discord.ui.View:
    """A button per stock, three to a row like the market card's tiles. Closed markets' buttons are greyed out."""
    view = discord.ui.View(timeout=None)
    for n, stock in enumerate(stocks[:25]):
        view.add_item(StockButton(stock, row=n // 3 if len(stocks) <= 15 else None, disabled=stock in closed))
    return view


def portfolio_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(TradeButton("buy"))
    view.add_item(TradeButton("sell"))
    return view


async def keep_worth_history():
    """
    Background task: on every full hour, save the net worth of everyone holding something. Stocks count at their
    last live price, which is right even while their market is closed.
    """
    while True:
        now = time.time()
        await asyncio.sleep(3600 - now % 3600 + 5)
        if not crypto_feed.feed.is_fresh():
            continue
        try:
            await asyncio.to_thread(record_worths, markets.prices())
        except Exception:
            logger.exception("Couldn't save the hourly net worths")


def setup(client):
    """Setup /portfolio, /stocks and the buttons. /crypto buy and sell are added in games/crypto.py."""

    @client.tree.command(name="portfolio", description="Your crypto and stocks: what they're worth and your profit")
    @app_commands.describe(user="Whose portfolio (leave empty for yours)")
    async def portfolio(interaction: discord.Interaction, user: discord.User = None):
        target = user or interaction.user
        await interaction.response.defer(thinking=True)
        card = portfolio_card(target)
        await send_card(interaction, render_portfolio_card, card, portfolio_text(card), portfolio_view())

    stocks = app_commands.Group(name="stocks", description="Buy and hold real US stocks")
    stock_choices = [app_commands.Choice(name=f"{s} · {ASSETS[s][0]}", value=s) for s in STOCKS]

    @stocks.command(name="market", description="Live prices of every stock you can buy")
    async def market(interaction: discord.Interaction):
        feed = stock_feed.feed
        if not feed.is_fresh():
            await interaction.response.send_message(UNAVAILABLE, ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        series = {stock: feed.since(stock, time.time() - 60 * 60) for stock in STOCKS}
        closed = {stock for stock in STOCKS if not feed.is_trading(stock)}
        view = stock_market_view(list(series), closed)
        try:
            async with DRAW_SLOTS:
                png = await asyncio.to_thread(render_market_card, series, closed, "STOCK MARKET",
                                              "Live quotes · last hour · press a stock below to trade", "CLOSED",
                                              "no live quotes right now (night, weekend or a US holiday)")
        except Exception:
            logger.exception("Failed to draw the stock market, sending text instead")
            lines = [f"**{s}** {price_text(p[-1][1])}{' · closed' if s in closed else ''}"
                     for s, p in series.items() if p]
            await interaction.followup.send(embed=discord.Embed(title="📈 Stock market", description="\n".join(lines),
                                                                color=discord.Color.gold()), view=view)
            return
        await interaction.followup.send(file=discord.File(io.BytesIO(png), filename="stocks.png"), view=view)

    @stocks.command(name="buy", description="Buy a real stock at its live price and hold it (1 coin = $1)")
    @app_commands.describe(stock="The stock", coins="Coins to spend: a number, all or half")
    @app_commands.choices(stock=stock_choices)
    async def buy_command(interaction: discord.Interaction, stock: app_commands.Choice[str], coins: Bet):
        await buy(interaction, stock.value, coins)

    @stocks.command(name="sell", description="Sell a stock you hold at its live price")
    @app_commands.describe(stock="The stock", amount="all, half, or the coins' worth to sell, like 500")
    @app_commands.choices(stock=stock_choices)
    async def sell_command(interaction: discord.Interaction, stock: app_commands.Choice[str], amount: str = "all"):
        await sell(interaction, stock.value, amount)

    client.tree.add_command(stocks)
    client.add_dynamic_items(TradeButton, StockButton)
