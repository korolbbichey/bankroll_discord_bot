"""
General commands for the BankRoll Discord Bot.
"""

from datetime import datetime

import discord

from ..config import AUTOPLAY_MAX_SPINS, BAILOUT_AMOUNT, SLOT_PAYOUTS, DAILY_STREAK_REWARDS, MIN_BET, MAX_BET, \
    VOTE_REWARD, CRYPTO_MAX_BET, CRYPTO_PAYOUT, CRYPTO_COINS, CRYPTO_TRADE_FEE, QUEST_BONUS, QUEST_MIN_BET, \
    QUEST_REWARDS
from ..utils import fmt
from .. import changelog
from ..changelog import CHANGELOG, UPDATES_SHOWN, current_version, versions

TOS_URL = "https://gist.github.com/korolbbichey/ec9757512835365e37c3c8823d096ccb"
PRIVACY_URL = "https://gist.github.com/korolbbichey/4557c6c2da93ecd2910f021005166b1b"
GITHUB_URL = "https://github.com/korolbbichey/bankroll_discord_bot"

ROULETTE_PAYOUTS = (
    "🔴 Red / ⚫ Black · Odd / Even · 1-18 / 19-36 — **2x**\n"
    "1st / 2nd / 3rd 12 — **3x** · A single number 0-36 — **36x**"
)

PLAY_ANYWHERE = (
    "Add Bankroll to your profile and use it on any server or in DMs — "
    "open the bot's profile → **Add App** → **Add to My Apps**."
)


def build_help_embed() -> discord.Embed:
    embed = discord.Embed(
        title="📖 Bankroll — Commands",
        description="Casino games with virtual coins. No real money involved!",
        color=discord.Color.gold(),
    )
    embed.add_field(name="🎮 Games", value=(
        "`/slots <bet>` — 3x3 slot machine, every line pays\n"
        f"`/slots <bet> spins:20 stop_loss:100` — autoplay up to {AUTOPLAY_MAX_SPINS} spins\n"
        "`/blackjack <bet>` — Hit, Stand or Double down\n"
        "`/coinflip <guess> <bet>` — guess right to double your bet\n"
        "`/roulette <on> <bet>` — bet on a color, odd/even, a dozen or a number\n"
        "`/duel <user> <bet>` — challenge a friend, the winner takes both bets\n"
        f"`/crypto bet <coin> <up/down> <bet> <minutes>` — real crypto prices: guess right for {CRYPTO_PAYOUT:g}x "
        f"(up to {fmt(CRYPTO_MAX_BET)})\n"
        "`/crypto market` — live prices of every coin\n"
        "`/crypto buy` · `/crypto sell` · `/portfolio` — hold real coins at their live price (1% fee per trade)\n"
        "`/stocks market` · `/stocks buy` · `/stocks sell` — real US stocks, in the same portfolio\n"
        f"`<bet>`: {fmt(MIN_BET)}–{fmt(MAX_BET)} coins, or `all` / `half` of your balance"
    ), inline=False)
    embed.add_field(name="💰 Economy", value=(
        "`/balance [user]` — check a balance\n"
        f"`/daily_reward` — 💰 {fmt(DAILY_STREAK_REWARDS[0])}–{fmt(DAILY_STREAK_REWARDS[-1])} daily, grows with a 🔥 streak\n"
        "`/work` — a quick casino job for coins, once an hour\n"
        f"`/quests` — three quests a day for 💰 {fmt(QUEST_REWARDS['easy'])}–{fmt(QUEST_REWARDS['hard'])}, "
        f"+{fmt(QUEST_BONUS)} for all three (bets of {fmt(QUEST_MIN_BET)}+ count)\n"
        "`/advent` — the winter calendar: a door a day, Dec 14 to 31, and a New Year's prize\n"
        f"`/vote` — vote for the bot on top.gg for 💰 {fmt(VOTE_REWARD)}, every 12 hours\n"
        f"`/bailout` — out of coins? Get 💰 {fmt(BAILOUT_AMOUNT)}, once a day\n"
        "`/shop` — new looks for your profile card and slot machine\n"
        "`/pay <user> <amount>` — send coins to a friend\n"
        "`/paystats [user]` — who sent coins to whom, and who owes whom\n"
        "`/leaderboard` — richest players and your position\n"
        "`/profile [user]` — player card: level, title and stats\n"
        "`/badges [user]` — every badge, how to earn it and the coins it pays\n"
        "`/updates` — what changed in the bot lately\n"
        "`/feedback` — send an idea or a bug report to the developer"
    ), inline=False)
    embed.add_field(name="🎰 Slot payouts (per line)", value="\n".join(
        f"{combo} — **{multiplier}x**" for combo, multiplier in SLOT_PAYOUTS.items()
    ), inline=False)
    embed.add_field(name="🎡 Roulette payouts", value=ROULETTE_PAYOUTS, inline=False)
    embed.add_field(name="🌍 Play anywhere", value=PLAY_ANYWHERE, inline=False)
    embed.add_field(name="📜 Links", value=(f"[Source code on GitHub]({GITHUB_URL}) · [Terms of Service]({TOS_URL}) · "
                                           f"[Privacy Policy]({PRIVACY_URL})"), inline=False)
    return embed


def build_announcement_embed() -> discord.Embed:
    """The one-time update announcement (see ANNOUNCEMENT_ID in config)."""
    embed = discord.Embed(
        title="📈 Bankroll v3.0: Markets",
        description=("Your coins can work for you now. Buy real crypto and stocks at their live price and hold them "
                     "as long as you like: **1 coin here = $1**, so they go up and down exactly like the real thing."),
        color=discord.Color.gold(),
    )
    embed.add_field(name="🪙 Crypto", value=(
        f"`/crypto buy` — {', '.join(CRYPTO_COINS[:-1])} or {CRYPTO_COINS[-1]}, at the live Binance price.\n"
        "`/crypto sell` — all, half or any amount"
    ), inline=False)
    embed.add_field(name="📈 Stocks", value=(
        "`/stocks market` — Nvidia, Apple, Alphabet, Tesla, SpaceX, Strategy, Robinhood, the S&P 500, the Nasdaq-100 "
        "and gold. Press a stock to buy or sell it. Most of them trade even on weekends"
    ), inline=False)
    embed.add_field(name="💼 Your portfolio", value=(
        "`/portfolio` — what it's all worth, your profit on every coin and stock and your net worth over the last "
        "7 days, with **Buy** and **Sell** right under it. `/portfolio @friend` shows theirs"
    ), inline=False)
    embed.add_field(name="📏 How it works", value=(
        f"Every buy and sell has a {CRYPTO_TRADE_FEE:.0%} fee · a trade takes the first live price after your command "
        "· a stock can only be traded while its market is live · prices keep moving even while the bot is offline"
    ), inline=False)
    embed.add_field(name="🏆 Leaderboard", value=(
        "Ranks now count what you've invested too: net worth = balance + crypto + stocks"
    ), inline=False)
    embed.set_footer(text="Start with /stocks market • Bets on crypto prices are still in /crypto bet")
    return embed


def build_updates_embed() -> discord.Embed:
    """The latest changelog entries, newest first, each with its version; major updates are marked."""
    version_of = versions()
    embed = discord.Embed(title=f"📰 What's new in Bankroll {current_version()}", color=discord.Color.gold())
    if changelog.COMING_SOON:
        embed.add_field(name="👀 Coming soon", value=changelog.COMING_SOON, inline=False)
    for entry in CHANGELOG[:UPDATES_SHOWN]:
        day = datetime.strptime(entry.date, "%Y-%m-%d").strftime("%b %d").replace(" 0", " ")
        mark = "🚀 " if entry.kind == "major" else ""
        embed.add_field(name=f"{mark}{version_of[entry.id]} · {day} — {entry.title}",
                        value="\n".join(f"• {line}" for line in entry.lines)[:1024], inline=False)
    embed.set_footer(text="Ideas or bugs? Tell us, they shape the next update!")
    return embed


def setup(client):
    """Setup general commands."""

    @client.tree.command(name="updates", description="What changed in the bot lately")
    async def updates_command(interaction: discord.Interaction):
        await interaction.response.send_message(embed=build_updates_embed(), ephemeral=True)

    @client.tree.command(name="help", description="List all commands, slot payouts and the Terms of Service")
    async def help_command(interaction: discord.Interaction):
        await interaction.response.send_message(embed=build_help_embed(), ephemeral=True)
