"""
Holding real crypto: /crypto buy, /crypto sell and /portfolio.

Coins are bought and sold at their real Binance price, 1 bot coin = $1, with a CRYPTO_TRADE_FEE on every buy
and sell (see config for why). Like a bet's entry, a trade's price is the first price seen *after* the command,
so a faster price elsewhere doesn't help. Trades only happen while prices are fresh and the pair is trading.
Every hour the net worth of everyone holding crypto is saved for the portfolio's 7-day chart.
"""

import asyncio
import io
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import discord
from discord import app_commands

from ..config import CRYPTO_COINS, CRYPTO_MIN_TRADE, CRYPTO_TRADE_FEE, MAX_BET
from ..crypto_card import (COINS, Holding, PortfolioCard, TradeCard, amount_text, price_text, render_portfolio_card,
                           render_trade_card)
from .. import crypto_feed
from ..database import (buy_crypto, get_balance, get_holdings, get_worth_history, record_worths, sell_crypto)
from ..utils import DRAW_SLOTS, InvalidBet, display_name, fmt, parse_bet

logger = logging.getLogger(__name__)

PRICE_WAIT = 20  # seconds to wait for the trade's price before giving up (nothing is taken)
UNAVAILABLE = "📉 Crypto prices aren't available right now, so nothing was bought or sold. Try again in a minute."


def can_trade(coin: str) -> str | None:
    """Why this coin can't be traded right now, or None."""
    feed = crypto_feed.feed
    if coin not in CRYPTO_COINS:
        return f"❌ {coin} can't be traded anymore."
    if not feed.is_fresh():
        return UNAVAILABLE
    if not feed.is_trading(coin):
        return f"⏸️ Trading of {coin} is paused on the exchange right now. Try another coin or come back later."
    return None


async def send_card(interaction: discord.Interaction, render, card, fallback: str, view=None):
    try:
        async with DRAW_SLOTS:
            png = await asyncio.to_thread(render, card)
    except Exception:
        logger.exception("Failed to draw a portfolio card, sending text instead")
        await interaction.edit_original_response(content=fallback, view=view)
        return
    await interaction.edit_original_response(attachments=[discord.File(io.BytesIO(png), filename="portfolio.png")],
                                             view=view)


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
    point = await crypto_feed.feed.price_after(coin, time.time(), PRICE_WAIT)
    if point is None:
        await interaction.edit_original_response(content=UNAVAILABLE)
        return
    trade = buy_crypto(user_id, coin, coins, point[1])
    if trade == "no_coins":
        await interaction.edit_original_response(content="❌ You don't have enough coins for that anymore.")
        return
    card = TradeCard("buy", coin, trade.amount, trade.price, trade.coins, trade.fee, trade.held, trade.balance)
    await send_card(interaction, render_trade_card, card,
                    f"🪙 Bought **{amount_text(trade.amount)} {coin}** at {price_text(trade.price)} for "
                    f"{fmt(trade.coins)} (fee {fmt(trade.fee)}). 💰 Balance: **{fmt(trade.balance)}**",
                    portfolio_view())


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
    point = await crypto_feed.feed.price_after(coin, time.time(), PRICE_WAIT)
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
                     trade.profit, avg_price)
    await send_card(interaction, render_trade_card, card,
                    f"🪙 Sold **{amount_text(trade.amount)} {coin}** at {price_text(trade.price)} for "
                    f"{fmt(trade.coins)} (fee {fmt(trade.fee)}), {'+' if trade.profit >= 0 else ''}{fmt(trade.profit)} "
                    f"profit. 💰 Balance: **{fmt(trade.balance)}**", portfolio_view())


# ---------- /portfolio ----------

def portfolio_card(user: discord.abc.User) -> PortfolioCard:
    prices = crypto_feed.feed.prices()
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
    return "\n".join(lines) if card.holdings else lines[0] + "\nNo crypto yet. Buy some with `/crypto buy`."


class TradeForm(discord.ui.Modal):
    """Buy: any coin and the coins to spend. Sell: a coin the player holds and how much of it."""

    def __init__(self, side: str, coins: list[str], balance: int):
        super().__init__(title="Buy crypto" if side == "buy" else "Sell crypto")
        self.side = side
        self.coin = discord.ui.Select(options=[
            discord.SelectOption(label=f"{coin} · {COINS[coin][0]}", value=coin) for coin in coins if coin in COINS])
        self.amount = discord.ui.TextInput(placeholder="500, 2.5k, all or half", max_length=20,
                                           default="all" if side == "sell" else None)
        fee = f"{CRYPTO_TRADE_FEE:.0%} fee"
        self.add_item(discord.ui.Label(text="Coin", component=self.coin))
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
            coins = list(CRYPTO_COINS)
        else:
            coins = [row[0] for row in get_holdings(user_id)]
            if not coins:
                await interaction.response.send_message("You don't have any crypto to sell. Press **Buy** first.",
                                                        ephemeral=True)
                return
        await interaction.response.send_modal(TradeForm(self.side, coins[:25], get_balance(user_id)))


def portfolio_view() -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    view.add_item(TradeButton("buy"))
    view.add_item(TradeButton("sell"))
    return view


async def keep_worth_history():
    """Background task: on every full hour, save the net worth of everyone holding crypto."""
    while True:
        now = time.time()
        await asyncio.sleep(3600 - now % 3600 + 5)
        feed = crypto_feed.feed
        if not feed.is_fresh():
            continue
        try:
            await asyncio.to_thread(record_worths, feed.prices())
        except Exception:
            logger.exception("Couldn't save the hourly net worths")


def setup(client):
    """Setup /portfolio and the Buy and Sell buttons. /crypto buy and sell are added in games/crypto.py."""

    @client.tree.command(name="portfolio", description="Your crypto: what it's worth now and your profit")
    @app_commands.describe(user="Whose portfolio (leave empty for yours)")
    async def portfolio(interaction: discord.Interaction, user: discord.User = None):
        target = user or interaction.user
        await interaction.response.defer(thinking=True)
        card = portfolio_card(target)
        await send_card(interaction, render_portfolio_card, card, portfolio_text(card), portfolio_view())

    client.add_dynamic_items(TradeButton)
