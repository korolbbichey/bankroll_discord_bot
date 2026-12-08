import asyncio
import io
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from PIL import Image

import main
from bot import crypto_feed, markets, stock_feed
from bot.config import STOCKS
from bot.crypto_card import (Holding, PortfolioCard, TradeCard, amount_text, render_market_card,
                             render_portfolio_card, render_trade_card)
from bot.games import crypto, portfolio
from bot.stock_feed import StockFeed
from bot.utils import InvalidBet

from conftest import make_interaction


class Feed:
    """Fresh prices that don't move: every trade happens at PRICES."""

    def __init__(self, prices, fresh=True, paused=()):
        self.price_map, self.fresh, self.paused = prices, fresh, set(paused)

    def is_fresh(self):
        return self.fresh

    def is_trading(self, coin):
        return coin not in self.paused

    def prices(self):
        return dict(self.price_map)

    async def price_after(self, coin, moment, timeout):
        return (time.time(), self.price_map[coin]) if self.fresh else None

    def since(self, coin, start):
        """A flat last hour, for the chart on a trade's ticket."""
        return [(time.time() - 60 * k, self.price_map[coin]) for k in range(60, 0, -1)]


@pytest.fixture
def feed(monkeypatch):
    feed = Feed({"BTC": 50_000.0, "SOL": 100.0, "DOGE": 0.05})
    monkeypatch.setattr(crypto_feed, "feed", feed)
    return feed


@pytest.fixture
def quick_draw(monkeypatch):
    class Slots:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False
    monkeypatch.setattr(portfolio, "DRAW_SLOTS", Slots())

    async def to_thread(function, *args):
        return function(*args)
    monkeypatch.setattr(portfolio.asyncio, "to_thread", to_thread)


# ---------- the database ----------

def test_fee(db):
    assert [db.crypto_fee(c) for c in (0, 10, 99, 100, 101, 1000, 150.5)] == [0, 1, 1, 1, 2, 10, 2]


def test_buy_and_sell_everything(db):
    db.set_balance(1, 5000)
    trade = db.buy_crypto(1, "SOL", 1000, 100.0)
    assert (trade.fee, trade.amount, trade.balance) == (10, 9.9, 4000)
    assert db.get_holdings(1) == [("SOL", 9.9, 100.0, 1000.0)]

    trade = db.sell_crypto(1, "SOL", None, 110.0)
    # 9.9 SOL * 110 = 1,089, minus the 1% fee (11) = 1,078: 78 more than the 1,000 paid
    assert (trade.amount, trade.coins, trade.fee, trade.profit, trade.held) == (9.9, 1078, 11, 78, 0)
    assert db.get_balance(1) == 5078
    assert db.get_holdings(1) == []


def test_two_buys_average_and_a_partial_sell(db):
    db.set_balance(1, 5000)
    db.buy_crypto(1, "SOL", 1011, 100.0)   # fee 11: 10 SOL
    db.buy_crypto(1, "SOL", 1011, 200.0)   # 5 SOL
    (coin, amount, avg_price, cost), = db.get_holdings(1)
    assert (amount, round(avg_price, 4), cost) == (15, 133.3333, 2022)

    trade = db.sell_crypto(1, "SOL", 5, 150.0)    # a third of it, which cost 674
    assert trade.coins == 750 - 8 and trade.profit == 742 - 674
    (_, amount, avg_price, cost), = db.get_holdings(1)
    assert (amount, round(avg_price, 4), cost) == (10, 133.3333, 1348)


def test_cant_buy_more_than_the_balance_or_sell_what_you_dont_have(db):
    db.set_balance(1, 500)
    assert db.buy_crypto(1, "BTC", 501, 50_000.0) == "no_coins"
    assert db.get_balance(1) == 500
    assert db.sell_crypto(1, "BTC", None, 50_000.0) == "none"


def test_a_new_player_can_buy_with_the_starting_coins(db):
    trade = db.buy_crypto(77, "DOGE", 100, 0.05)
    assert trade.balance == 0 and trade.amount == 1980


def test_leaderboard_counts_crypto(db):
    db.set_balance(1, 100)
    db.set_balance(2, 500)
    db.set_balance(1, 1100)
    db.buy_crypto(1, "BTC", 1000, 50_000.0)     # 0.0198 BTC, worth 990 at 50,000 and 1,980 at 100,000
    assert [row[0] for row in db.get_leaderboard(5)] == [2, 1], "without prices: by balance"
    prices = {"BTC": 100_000.0}
    assert [row[:2] for row in db.get_leaderboard(5, prices)] == [(1, 2080), (2, 500)]
    assert db.get_rank(1, prices) == 1 and db.get_rank(2, prices) == 2
    assert db.get_leaderboard_row(1, prices)[1] == 2080


def test_no_bailout_while_holding_crypto(db):
    db.set_balance(1, 100)
    db.buy_crypto(1, "BTC", 100, 50_000.0)
    assert db.claim_bailout(1, crypto_value=99)[0] == "has_crypto"
    assert db.claim_bailout(1, crypto_value=0.5)[0] == "ok", "dust doesn't count"


def test_worth_history(db):
    db.set_balance(1, 1100)
    db.set_balance(2, 700)
    db.buy_crypto(1, "SOL", 1000, 100.0)
    now = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
    assert db.record_worths({"SOL": 120.0}, now=now - timedelta(days=9)) == 1
    assert db.record_worths({"SOL": 120.0}, now=now) == 1, "only players holding crypto"
    assert db.get_worth_history(1, now - timedelta(days=7)) == [(now, 100 + 1188)]
    assert db.get_worth_history(1, now - timedelta(days=30)) == [(now, 1288)], "older than 8 days is removed"


# ---------- the commands ----------

def test_buy_command(db, feed, quick_draw):
    db.set_balance(1, 2000)
    interaction = make_interaction(1, done=False)
    asyncio.run(portfolio.buy(interaction, "SOL", 1000))
    assert db.get_holdings(1)[0][:2] == ("SOL", 9.9)
    sent = interaction.edit_original_response.call_args.kwargs
    assert sent["attachments"][0].filename == "portfolio.png"
    assert [item.item.label for item in sent["view"].children] == ["Buy", "Sell"]
    # anyone can press a stock's button in /stocks market, so the ticket says whose trade it is
    assert sent["content"] == f"🧾 {interaction.user.mention} bought **SOL**"


@pytest.mark.parametrize("coins, balance, message", [
    (5, 100, "smallest buy"), (200_000, 300_000, "biggest buy"), (500, 100, "enough coins")])
def test_buy_limits(db, feed, coins, balance, message):
    db.set_balance(1, balance)
    interaction = make_interaction(1, done=False)
    asyncio.run(portfolio.buy(interaction, "SOL", coins))
    assert message in interaction.response.send_message.call_args.args[0]
    assert db.get_balance(1) == balance


def test_no_trades_without_fresh_prices_or_while_paused(db, feed):
    db.set_balance(1, 1000)
    feed.paused = {"SOL"}
    interaction = make_interaction(1, done=False)
    asyncio.run(portfolio.buy(interaction, "SOL", 500))
    assert "paused" in interaction.response.send_message.call_args.args[0]
    feed.fresh = False
    asyncio.run(portfolio.buy(interaction, "BTC", 500))
    assert "aren't available" in interaction.response.send_message.call_args.args[0]
    assert db.get_balance(1) == 1000


@pytest.mark.parametrize("how, left", [("all", 0), ("half", 4.95), ("495", 4.95), ("2k", 0)])
def test_sell_command(db, feed, quick_draw, how, left):
    db.set_balance(1, 1000)
    db.buy_crypto(1, "SOL", 1000, 100.0)
    asyncio.run(portfolio.sell(make_interaction(1, done=False), "SOL", how))
    held = db.get_holdings(1)
    assert (round(held[0][1], 6) if held else 0) == left


def test_selling_something_you_dont_have(db, feed):
    interaction = make_interaction(1, done=False)
    asyncio.run(portfolio.sell(interaction, "BTC", "all"))
    assert "don't have any BTC" in interaction.response.send_message.call_args.args[0]


def test_parse_sell():
    assert portfolio.parse_sell(" ALL ") == ("all", 0)
    assert portfolio.parse_sell("2.5k") == ("coins", 2500)
    for bad in ("lots", "0"):
        with pytest.raises(InvalidBet):
            portfolio.parse_sell(bad)


def test_sell_button_without_crypto(db):
    interaction = make_interaction(1, done=False)
    asyncio.run(portfolio.TradeButton("sell").callback(interaction))
    assert "don't have anything" in interaction.response.send_message.call_args.args[0]


def test_trade_form(db, feed, quick_draw):
    db.set_balance(1, 1000)
    interaction = make_interaction(1, done=False)
    interaction.response.send_modal = AsyncMock()
    asyncio.run(portfolio.TradeButton("buy").callback(interaction))
    form = interaction.response.send_modal.call_args.args[0]
    assert len(form.coin.options) == len(crypto.CRYPTO_COINS) + len(STOCKS)
    assert form.coin.options[-1].description == "Stock"
    form.coin._values, form.amount._value = ["DOGE"], "half"
    asyncio.run(form.on_submit(make_interaction(1, done=False)))
    assert db.get_balance(1) == 500 and db.get_holdings(1)[0][0] == "DOGE"

    interaction.response.send_modal = AsyncMock()
    asyncio.run(portfolio.TradeButton("sell").callback(interaction))
    form = interaction.response.send_modal.call_args.args[0]
    assert [o.value for o in form.coin.options] == ["DOGE"] and form.amount.default == "all"


def test_portfolio_command(db, feed, quick_draw):
    db.set_balance(1, 1000)
    db.buy_crypto(1, "BTC", 500, 40_000.0)

    async def go():
        client = main.BankRollBot()
        portfolio.setup(client)
        interaction = make_interaction(1, done=False)
        await client.tree.get_command("portfolio").callback(interaction)
        return interaction
    sent = asyncio.run(go()).edit_original_response.call_args.kwargs
    assert sent["attachments"][0].filename == "portfolio.png"


def test_crypto_has_buy_and_sell(db):
    async def go():
        client = main.BankRollBot()
        crypto.setup(client)
        return sorted(command.name for command in client.tree.get_command("crypto").commands)
    assert asyncio.run(go()) == ["bet", "buy", "market", "sell"]


# ---------- stocks ----------

def test_a_stock_is_open_only_while_its_quotes_move():
    feed = StockFeed(["NVDA", "AAPL"])
    feed.trading = {"NVDA", "AAPL"}
    now = 10_000.0
    feed.note_quotes({"NVDA": 150.0, "AAPL": 350.0}, now - 20)
    feed.add({"NVDA": 150.0, "AAPL": 350.0}, now - 20)
    assert not feed.is_open("NVDA", now), "the first quote after a start proves nothing"
    feed.note_quotes({"NVDA": 150.1, "AAPL": 350.0}, now - 10)
    feed.add({"NVDA": 150.1, "AAPL": 350.0}, now - 10)
    assert feed.is_open("NVDA", now) and not feed.is_open("AAPL", now)
    assert not feed.is_open("NVDA", now + stock_feed.QUIET_SECONDS), "quiet for 10 minutes: closed"
    feed.trading = {"AAPL"}
    assert not feed.is_open("NVDA", now), "the pair isn't online"


def test_the_quotes_of_a_stock_are_the_middle_of_bid_and_ask():
    class Reply:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        def raise_for_status(self):
            pass

        async def json(self, content_type=None):
            return {"error": [], "result": {
                "NVDAxUSD": {"b": ["156.30", "1", "1"], "a": ["156.40", "1", "1"]},
                "AAPLxUSD": {"b": ["340.00", "1", "1"], "a": ["352.00", "1", "1"]}}}  # a 3.5% spread

    class Session:
        def get(self, url, params):
            assert params["asset_class"] == "tokenized_asset" and "NVDAxUSD" in params["pair"]
            return Reply()
    quotes = asyncio.run(stock_feed.fetch_quotes(Session(), ["NVDA", "AAPL", "TSLA"]))
    assert quotes == {"NVDA": 156.35}, "a wide spread doesn't count, a missing stock is left out"


def test_every_stock_has_a_market(monkeypatch):
    assert markets.feed_for("NVDA") is stock_feed.feed and markets.feed_for("BTC") is crypto_feed.feed
    assert markets.feed_for("PEPE") is None
    assert not set(STOCKS) & set(crypto.CRYPTO_COINS)


@pytest.fixture
def stocks(monkeypatch):
    feed = Feed({"NVDA": 150.0, "AAPL": 350.0}, paused={"AAPL"})
    monkeypatch.setattr(stock_feed, "feed", feed)
    return feed


def test_buy_and_sell_a_stock(db, feed, stocks, quick_draw):
    db.set_balance(1, 2000)
    asyncio.run(portfolio.buy(make_interaction(1, done=False), "NVDA", 1500))
    assert db.get_holdings(1)[0][:2] == ("NVDA", 9.9)
    asyncio.run(portfolio.sell(make_interaction(1, done=False), "NVDA", "all"))
    assert db.get_holdings(1) == [] and db.get_balance(1) == 500 + 1485 - 15


def test_a_closed_stock_cant_be_traded(db, feed, stocks):
    db.set_balance(1, 2000)
    interaction = make_interaction(1, done=False)
    asyncio.run(portfolio.buy(interaction, "AAPL", 500))
    assert "market is closed" in interaction.response.send_message.call_args.args[0]
    assert db.get_balance(1) == 2000


def test_stock_market_and_its_buttons(db, feed, stocks, quick_draw):
    view = portfolio.stock_market_view(["NVDA", "AAPL"], closed={"AAPL"})
    assert [(i.item.custom_id, i.item.disabled) for i in view.children] == [("stocks:pick:NVDA", False),
                                                                            ("stocks:pick:AAPL", True)]
    db.set_balance(1, 1000)
    db.buy_crypto(1, "NVDA", 100, 150.0)
    interaction = make_interaction(1, done=False)
    interaction.response.send_modal = AsyncMock()
    asyncio.run(portfolio.StockButton("NVDA").callback(interaction))
    form = interaction.response.send_modal.call_args.args[0]
    assert [o.value for o in form.action.options] == ["buy", "sell"]
    form.action._values, form.amount._value = ["sell"], "all"
    asyncio.run(form.on_submit(make_interaction(1, done=False)))
    assert db.get_holdings(1) == []

    closed = make_interaction(1, done=False)
    asyncio.run(portfolio.StockButton("AAPL").callback(closed))
    assert "market is closed" in closed.response.send_message.call_args.args[0]


def test_stock_commands(db, stocks, quick_draw, monkeypatch):
    real = StockFeed()
    real.add({s: 100.0 for s in STOCKS}, time.time())
    monkeypatch.setattr(stock_feed, "feed", real)

    async def go():
        client = main.BankRollBot()
        portfolio.setup(client)
        group = client.tree.get_command("stocks")
        interaction = make_interaction(1, done=False)
        await group.get_command("market").callback(interaction)
        return sorted(c.name for c in group.commands), interaction
    names, interaction = asyncio.run(go())
    assert names == ["buy", "market", "sell"]
    sent = interaction.followup.send.call_args.kwargs
    assert sent["file"].filename == "stocks.png"
    assert all(item.item.disabled for item in sent["view"].children), "no live quotes yet: every market closed"


def test_stock_market_card_draws():
    now = time.time()
    png = render_market_card({"NVDA": [(now - 60, 150.0), (now, 151.0)], "AAPL": [(now, 350.0)], "GLD": []},
                             {"AAPL", "GLD"}, "STOCK MARKET", "subtitle", "CLOSED", "Market closed")
    assert Image.open(io.BytesIO(png)).width == 1000


# ---------- the cards ----------

def test_amount_text():
    assert [amount_text(a) for a in (25_000, 18.5, 1.2, 0.0412, 0.0000123, 0)] == \
        ["25,000", "18.5", "1.2", "0.04120", "0.00001230", "0"]


def portfolio_card(holdings, history=()):
    return PortfolioCard("Player", 3140, holdings, list(history), time.time())


def test_portfolio_cards_draw():
    now = time.time()
    holdings = [Holding("BTC", 0.0412, 57_900, 2385, 60_555.41), Holding("DOGE", 25_000, 0.0644, 1610, 0.05912),
                Holding("HBAR", 30_000, 0.0481, 1443, None)]
    history = [(now - 7 * 86400 + h * 3600, 11_000 + h * 5) for h in range(7 * 24)]
    slivers = [Holding("NVDA", 0.64325, 155.46, 100, 153.9), Holding("BTC", 0.0008248, 60_013.4, 50, 60_050.0)]
    for card in (portfolio_card(holdings, history), portfolio_card(holdings), portfolio_card([]),
                 PortfolioCard("Player", 49_948, slivers, [], now)):  # holdings far smaller than the cash
        assert Image.open(io.BytesIO(render_portfolio_card(card))).width == 1000


def test_a_ticket_has_its_number_and_chart(db, feed, quick_draw, monkeypatch):
    drawn = []
    real = portfolio.render_trade_card
    monkeypatch.setattr(portfolio, "render_trade_card", lambda card: drawn.append(card) or real(card))
    db.set_balance(1, 2000)
    asyncio.run(portfolio.buy(make_interaction(1, done=False), "SOL", 1000))
    card = drawn[0]
    assert card.number == 1 and len(card.points) == 60


def test_trade_cards_draw():
    render_trade_card(TradeCard("buy", "BTC", 0.01635, 60_555.41, 1000, 10, 0.05755, 2140))
    render_trade_card(TradeCard("sell", "SOL", 18.5, 73.27, 1341, 14, 0, 4481, 82, 68.10))
    render_trade_card(TradeCard("sell", "SOL", 5, 60.0, 297, 3, 13.5, 4481, -40, 68.10))
