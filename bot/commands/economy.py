"""
Economy commands for the BankRoll Discord Bot.
"""

import asyncio
import io
import logging
from dataclasses import dataclass
from datetime import datetime

import discord
from discord import app_commands

from ..config import (
    BADGE_RARITY, BAILOUT_AMOUNT, COIN_EVENT_MIN, MAX_TRANSFER, MIN_BET, QUICK_PLAY_BET, RESULT_DELAY_MARGIN,
    SEASON_PRIZES, STARTING_BALANCE, WINTER_EVENT, badge_coins,
)
from ..games.blackjack import start_blackjack
from ..games.coinflip import start_coinflip
from ..games.roulette import OUTSIDE_BY_KEY, start_roulette
from ..games.slots import start_slots
from ..database import (
    get_balance, get_leaderboard, get_rank, get_player_count, claim_daily_reward, get_daily_streak,
    claim_bailout, get_leaderboard_row, get_user_profile, record_coin_event, transfer, save_username, get_player_progress, get_game_stats, get_badges,
    get_pay_stats, crypto_value,
)
from .. import markets, season
from ..chip_leaderboard import BUILD_FRAMES, FRAME_MS, LeaderboardEntry, render_chip_leaderboard
from .. import cosmetics
from ..profile_card import CardData
from ..vip_card import render_vip_card
from ..utils import fmt, display_name, avatar_hash, DRAW_SLOTS
from ..progression import (
    BADGES, BADGES_BY_ID, level_for_xp, level_progress, progress_bar, title_for_level, record_badges, send_notice,
)

LEADERBOARD_SIZE = 10
GAME_NAMES = {"slots": "Slots", "coinflip": "Coinflip", "blackjack": "Blackjack", "roulette": "Roulette", "duel": "Duels",
              "crypto": "Crypto"}
WARM_STREAK = 3
WEEK_STREAK = 7
MONTH_STREAK = 30
RARITY_MARKS = {"common": "🥉", "rare": "🥈", "epic": "🥇", "legendary": "💎"}
AVATAR_TIMEOUT = 3  # seconds per avatar


def crypto_prices() -> dict[str, float]:
    """Last known prices: the leaderboard and ranks count crypto and stocks at them (net worth = balance + them)."""
    return markets.prices()

logger = logging.getLogger(__name__)
STILL_SWAPS: set[asyncio.Task] = set()  # running swaps of a leaderboard GIF for its still, kept from the GC


def streak_text(days: int) -> str:
    return f"{days} day{'s' if days != 1 else ''}"


def games_text(count: int) -> str:
    return f"{fmt(count)} game{'s' if count != 1 else ''}"


@dataclass
class Board:
    """One ranking for /leaderboard: its top rows, the viewer's place in it, and how it's titled."""
    rows: list
    viewer_rank: int | None
    viewer_row: tuple | None
    total: int
    title: str
    text_title: str
    subtitle: str | None = None
    signed: bool = False
    empty: str = ""

    def amount(self, value: int) -> str:
        return f"{value:+,}" if self.signed else fmt(value)


def all_time_board(viewer_id: int) -> Board:
    prices = crypto_prices()
    return Board(get_leaderboard(LEADERBOARD_SIZE, prices), get_rank(viewer_id, prices),
                 get_leaderboard_row(viewer_id, prices), get_player_count(), "Leaderboard",
                 "🏆 Leaderboard — Top Richest Players")


def season_board(viewer_id: int) -> Board:
    """The winter season: net worth gained since it started. Only players who gained something are ranked."""
    everyone = season.board(crypto_prices())
    place = next(((rank, row) for rank, row in enumerate(everyone, start=1) if row[0] == viewer_id), (None, None))
    prizes = " / ".join(f"{coins // 1000}K" for coins in SEASON_PRIZES.values())
    return Board([row for row in everyone[:LEADERBOARD_SIZE] if row[1] > 0], *place, len(everyone),
                 "Winter Season", "❄️ Winter season — gained since Dec 14",
                 f"GAINED SINCE DEC 14  ·  {season.ends_text().upper()}  ·  TOP 3 WIN {prizes}", signed=True,
                 empty="Nobody has gained anything yet. Be the first!")


def safe_badges(user_id, badge_ids: list[str], check_wealth: bool = False):
    """Award badges without ever breaking the command that triggered them."""
    try:
        return record_badges(user_id, badge_ids, check_wealth)
    except Exception:
        logger.exception("Failed to award badges")
        return None


def win_rate(wins: int, losses: int) -> str:
    decided = wins + losses
    return f"{wins / decided * 100:.0f}%" if decided else "—"


PAY_STATS_SHOWN = 5


def pay_stats_embed(target: discord.abc.User, viewer: discord.abc.User) -> discord.Embed:
    """/paystats: coins the player got and sent with /pay, and the balance with each other player."""
    data = get_pay_stats(target.id)
    yours = target.id == viewer.id
    name = display_name(target)
    owner = "Your" if yours else f"{name}'s"
    embed = discord.Embed(title=f"💸 {owner} transfers", color=discord.Color.gold())
    embed.set_footer(text=f"Transfers of {fmt(COIN_EVENT_MIN)}+ count from Nov 1, smaller ones from Nov 25, 2026.")
    if not data["got"] and not data["sent"]:
        embed.description = ("You haven't" if yours else f"{name} hasn't") + " sent or got any coins with `/pay` yet."
        return embed

    names = {other: other_name or f"<@{other}>" for other, other_name, _, _ in data["got"] + data["sent"]}
    got = {other: coins for other, _, coins, _ in data["got"]}
    sent = {other: coins for other, _, coins, _ in data["sent"]}
    embed.description = f"📥 Got **{fmt(sum(got.values()))}** · 📤 Sent **{fmt(sum(sent.values()))}**"

    def lines(rows):
        return "\n".join(f"{names[other]} **{fmt(coins)}** ({transfers}×)"
                         for other, _, coins, transfers in rows[:PAY_STATS_SHOWN]) or "Nobody yet"
    embed.add_field(name="📥 Got from", value=lines(data["got"]), inline=True)
    embed.add_field(name="📤 Sent to", value=lines(data["sent"]), inline=True)

    who = "You" if yours else name
    balances = sorted(((got.get(other, 0) - sent.get(other, 0), other) for other in names), key=lambda b: -abs(b[0]))
    owes = [f"{who} owe{'' if yours else 's'} {names[other]} **{fmt(diff)}**" if diff > 0
            else f"{names[other]} owes {'you' if yours else name} **{fmt(-diff)}**"
            for diff, other in balances[:PAY_STATS_SHOWN] if diff]
    embed.add_field(name="⚖️ Who owes whom", value="\n".join(owes) or "All even", inline=False)
    return embed


class QuickPlayView(discord.ui.View):
    """One-click games with a small bet, so a new player doesn't have to learn the commands first."""

    def __init__(self):
        super().__init__(timeout=600)

    @staticmethod
    def quick_bet(user_id: int) -> int:
        return max(MIN_BET, min(QUICK_PLAY_BET, get_balance(user_id)))

    @discord.ui.button(label="🎰 Spin", style=discord.ButtonStyle.success)
    async def spin(self, interaction: discord.Interaction, _):
        await start_slots(interaction, self.quick_bet(interaction.user.id))

    @discord.ui.button(label="🪙 Flip heads", style=discord.ButtonStyle.primary)
    async def flip(self, interaction: discord.Interaction, _):
        await start_coinflip(interaction, "heads", self.quick_bet(interaction.user.id))

    @discord.ui.button(label="🃏 Blackjack", style=discord.ButtonStyle.primary)
    async def blackjack(self, interaction: discord.Interaction, _):
        await start_blackjack(interaction, self.quick_bet(interaction.user.id))

    @discord.ui.button(label="🔴 Roulette red", style=discord.ButtonStyle.primary)
    async def roulette(self, interaction: discord.Interaction, _):
        await start_roulette(interaction, OUTSIDE_BY_KEY["red"], self.quick_bet(interaction.user.id))


def setup(client):
    """Setup economy commands."""

    @client.tree.command(name="balance", description="Check your or another player's balance")
    @app_commands.describe(user="The player to check (leave empty for yourself)")
    async def balance(interaction: discord.Interaction, user: discord.User = None):
        target = user or interaction.user
        if target.bot:
            await interaction.response.send_message("❌ Bots don't have a balance.", ephemeral=True)
            return
        user_balance = get_balance(target.id)
        who = "Your" if target == interaction.user else f"{display_name(target)}'s"
        await interaction.response.send_message(f"💰 {who} balance: **{fmt(user_balance)}** coins")

    @client.tree.command(name="pay", description="Send coins to another player")
    @app_commands.describe(user="Who to send coins to", amount="How many coins to send")
    async def pay(interaction: discord.Interaction, user: discord.User, amount: app_commands.Range[int, 1, MAX_TRANSFER]):
        if user.id == interaction.user.id:
            await interaction.response.send_message("❌ You can't pay yourself.", ephemeral=True)
            return
        if user.bot:
            await interaction.response.send_message("❌ You can't pay a bot.", ephemeral=True)
            return
        if not transfer(interaction.user.id, user.id, amount):
            await interaction.response.send_message(
                f"❌ Not enough coins. Your balance: 💰 {fmt(get_balance(interaction.user.id))}", ephemeral=True
            )
            return
        save_username(user.id, display_name(user), avatar_hash(user))
        record_coin_event(user.id, "pay", amount, f"from {interaction.user.id}")
        await interaction.response.send_message(
            f"💸 {interaction.user.mention} sent **{fmt(amount)}** coins to {user.mention}!\n"
            f"{display_name(interaction.user)}'s balance: 💰 {fmt(get_balance(interaction.user.id))}\n"
            f"{display_name(user)}'s balance: 💰 {fmt(get_balance(user.id))}"
        )
        await send_notice(interaction, safe_badges(interaction.user.id, ["generous"]))

    @client.tree.command(name="paystats", description="Who sent coins to whom with /pay, and who owes whom")
    @app_commands.describe(user="The player to check (leave empty for yourself)")
    async def paystats(interaction: discord.Interaction, user: discord.User = None):
        target = user or interaction.user
        await interaction.response.send_message(embed=pay_stats_embed(target, interaction.user))

    @client.tree.command(name="bailout", description=f"Out of coins? Get {BAILOUT_AMOUNT} coins, once a day")
    async def bailout(interaction: discord.Interaction):
        held = crypto_value(interaction.user.id, crypto_prices())
        status, user_balance = claim_bailout(interaction.user.id, crypto_value=held)
        if status == "has_crypto":
            await interaction.response.send_message(
                f"❌ Bailouts are only for empty wallets. Your investments are worth 💰 {fmt(int(held))}: "
                "sell some with `/crypto sell` or `/stocks sell`.", ephemeral=True)
        elif status == "has_coins":
            await interaction.response.send_message(
                f"❌ Bailouts are only for empty wallets. You still have 💰 {fmt(user_balance)}.", ephemeral=True)
        elif status == "already_claimed":
            await interaction.response.send_message(
                "❌ You already got a bailout today. Try `/daily_reward`, or come back after 00:00 UTC.", ephemeral=True)
        else:
            await interaction.response.send_message(
                f"🛟 Here's 💰 **{fmt(BAILOUT_AMOUNT)}** to get you back in the game!", ephemeral=True, view=QuickPlayView())

    @client.tree.command(name="daily_reward", description="Claim your daily reward — keep a streak for bigger rewards")
    async def daily_reward(interaction: discord.Interaction):
        claim = claim_daily_reward(interaction.user.id)
        hours, minutes = divmod(claim.seconds_left // 60, 60)
        wait = f"{hours}h {minutes}m"

        if not claim.claimed:
            embed = discord.Embed(
                title="⏳ Already claimed today",
                description=f"Your next reward of **{fmt(claim.next_reward)}** coins is ready in **{wait}**.",
                color=discord.Color.light_grey(),
            )
            embed.add_field(name="🔥 Streak", value=streak_text(claim.streak), inline=True)
            embed.add_field(name="💰 Balance", value=fmt(claim.balance), inline=True)
            await interaction.response.send_message(embed=embed, ephemeral=True, view=QuickPlayView())
            return

        embed = discord.Embed(title=f"🎁 +{fmt(claim.reward)} coins!", color=discord.Color.green())
        if claim.is_new:
            embed.description = f"Welcome to Bankroll! You also got **{fmt(STARTING_BALANCE)}** starting coins."
        embed.add_field(name="🔥 Streak", value=streak_text(claim.streak), inline=True)
        embed.add_field(name="💰 Balance", value=fmt(claim.balance), inline=True)
        embed.set_footer(text=f"Come back in {wait} for {fmt(claim.next_reward)} coins. Miss a day and the streak resets.")
        await interaction.response.send_message(embed=embed, ephemeral=True, view=QuickPlayView())
        streak_badges = [badge for badge, days in (("streak_3", WARM_STREAK), ("week_streak", WEEK_STREAK),
                                                   ("month_streak", MONTH_STREAK))
                         if claim.streak >= days]
        await send_notice(interaction, safe_badges(interaction.user.id, streak_badges, check_wealth=True))

    async def resolve_unknown_players(rows: list) -> bool:
        """
        Look up players whose name or avatar hash isn't stored yet (e.g. they only received /pay, or haven't
        played since avatars started being stored). Each player is only looked up once, then it comes from the
        database. Returns whether any was looked up, so the rows are read again.
        """
        unknown = [row[0] for row in rows if not row[2] or row[3] is None]
        for user_id in unknown:
            try:
                user = client.get_user(user_id) or await client.fetch_user(user_id)
            except discord.HTTPException:
                continue
            save_username(user_id, display_name(user), avatar_hash(user))
        return bool(unknown)

    def leaderboard_embed(board: Board) -> discord.Embed:
        """The text version of the leaderboard, used when the image card can't be drawn."""
        medals = {1: "🥇", 2: "🥈", 3: "🥉"}
        lines = []
        for i, (_, value, username, _, _) in enumerate(board.rows, start=1):
            name = discord.utils.escape_markdown(username or "Unknown player")
            lines.append(f"{medals.get(i, f'`{i}.`')} **{name}** — {board.amount(value)} coins")
        embed = discord.Embed(title=board.text_title, description="\n".join(lines) or board.empty,
                              color=discord.Color.gold())
        footer = f"👥 Total players: {fmt(board.total)}"
        if board.viewer_rank:
            footer = f"Your position: #{board.viewer_rank} • 💰 {board.amount(board.viewer_row[1])}\n" + footer
        embed.set_footer(text=footer)
        return embed

    async def download_avatar(user_id: int, avatar_key: str | None) -> bytes | None:
        """Download an avatar for one card, directly from Discord's CDN. It is never stored."""
        if not avatar_key:
            return None
        url = f"https://cdn.discordapp.com/avatars/{user_id}/{avatar_key}.png?size=128"
        try:
            return await asyncio.wait_for(client.http.get_from_cdn(url), AVATAR_TIMEOUT)
        except Exception:
            return None  # a changed avatar or a slow network: the card shows the first letter instead

    async def draw_leaderboard(board: Board, viewer: discord.abc.User) -> tuple[bytes, bytes]:
        rows = board.rows
        viewer_outside = board.viewer_row is not None and board.viewer_rank > len(rows)
        avatars = await asyncio.gather(*[download_avatar(row[0], row[3]) for row in rows])
        viewer_avatar = await download_avatar(viewer.id, avatar_hash(viewer)) if viewer_outside else None

        entries = [
            LeaderboardEntry(rank, username or "Player", value, level_for_xp(xp), avatar, user_id == viewer.id)
            for rank, ((user_id, value, username, _, xp), avatar) in enumerate(zip(rows, avatars), start=1)
        ]
        viewer_entry = None
        if viewer_outside:
            viewer_entry = LeaderboardEntry(board.viewer_rank, display_name(viewer), board.viewer_row[1],
                                            level_for_xp(board.viewer_row[4]), viewer_avatar, True)
        async with DRAW_SLOTS:
            return await asyncio.to_thread(render_chip_leaderboard, entries, board.total, viewer_entry, WINTER_EVENT,
                                           title=board.title, subtitle=board.subtitle, signed=board.signed)

    @client.tree.command(name="leaderboard", description="The richest players, or the winter season's ranking")
    @app_commands.describe(board="The winter season (who gained the most since Dec 14) or all time")
    @app_commands.choices(board=[app_commands.Choice(name="Winter season", value="season"),
                                 app_commands.Choice(name="All time", value="all")])
    async def leaderboard(interaction: discord.Interaction, board: app_commands.Choice[str] = None):
        # during the season its ranking is the default: that's what the event is about
        kind = board.value if board else ("season" if season.is_on() else "all")
        if kind == "season" and not season.is_on():
            await interaction.response.send_message(
                "❄️ The winter season runs Dec 14 to Jan 7." if season.days_left() > 0 else
                "❄️ The winter season is over. Its winners have their badges: `/badges`", ephemeral=True)
            return
        make = season_board if kind == "season" else all_time_board
        ranking = make(interaction.user.id)
        if not ranking.rows and kind == "all":
            await interaction.response.send_message("No currency data available yet.", ephemeral=True)
            return

        # Downloading avatars and drawing can take longer than Discord's 3 seconds.
        await interaction.response.defer()
        if await resolve_unknown_players(ranking.rows):
            ranking = make(interaction.user.id)
        if not ranking.rows:
            await interaction.followup.send(embed=leaderboard_embed(ranking))
            return
        try:
            animation, still = await draw_leaderboard(ranking, interaction.user)
        except Exception:
            logger.exception("Failed to draw the leaderboard card, sending text instead")
            await interaction.followup.send(embed=leaderboard_embed(ranking))
            return
        message = await interaction.followup.send(file=discord.File(io.BytesIO(animation), filename="leaderboard.gif"),
                                                  wait=True)
        task = asyncio.create_task(show_still(message, still))
        STILL_SWAPS.add(task)
        task.add_done_callback(STILL_SWAPS.discard)

    async def show_still(message, still: bytes):
        """Once the chips have dropped, put the last frame in full colour in place of the GIF (avatars are photos)."""
        await asyncio.sleep(BUILD_FRAMES * FRAME_MS / 1000 + RESULT_DELAY_MARGIN)
        try:
            await message.edit(attachments=[discord.File(io.BytesIO(still), filename="leaderboard.png")])
        except discord.HTTPException:
            pass  # the GIF stays, which is fine

    def profile_embed(target, profile_data) -> discord.Embed:
        """The text version of the profile, used when the image card can't be drawn."""
        games, wins, losses, total_earned, largest_win = profile_data["stats"] or (0, 0, 0, 0, 0)
        bj_wins, bj_losses, bj_total_earned, bj_largest_win = profile_data["blackjack"] or (0, 0, 0, 0)
        xp, first_played = get_player_progress(target.id)
        level, xp_into_level, level_span = level_progress(xp)
        title = title_for_level(level)

        embed = discord.Embed(
            title=f"{title.emoji} {display_name(target)}",
            description=(
                f"**{title.name}** · Level {level}\n"
                f"{progress_bar(xp_into_level, level_span)}  {fmt(xp_into_level)} / {fmt(level_span)} XP"
            ),
            color=title.color,
        )
        embed.set_thumbnail(url=target.display_avatar.url)

        rank = get_rank(target.id, crypto_prices())
        streak = get_daily_streak(target.id)
        embed.add_field(
            name="💰 Wallet",
            value=f"**{fmt(profile_data['balance'])}** coins"
                  + (f" · Rank #{rank}" if rank else "")
                  + (f" · 🔥 {streak_text(streak)} streak" if streak else ""),
            inline=False,
        )

        earned = get_badges(target.id)
        unlocked = [badge for badge in BADGES if badge.id in earned]
        locked = [badge for badge in BADGES if badge.id not in earned]
        badge_lines = ["  ".join(f"{b.emoji} {b.name}" for b in unlocked) or "None yet — win a game to earn your first!"]
        if locked:
            badge_lines.append(f"🔒 Next: {locked[0].emoji} **{locked[0].name}** — {locked[0].description}")
        embed.add_field(name=f"🏅 Badges ({len(unlocked)}/{len(BADGES)})", value="\n".join(badge_lines), inline=False)

        stat_lines = [
            f"🎰 **Slots, Coinflip & Roulette** — {games_text(games)} · {win_rate(wins, losses)} wins · best +{fmt(largest_win)}",
            f"🃏 **Blackjack** — {games_text(bj_wins + bj_losses)} · {win_rate(bj_wins, bj_losses)} wins · best +{fmt(bj_largest_win)}",
            f"💸 Total won: **{fmt(total_earned + bj_total_earned)}** coins",
        ]
        favorites = []
        game_stats = get_game_stats(target.id)
        if game_stats:
            favorite_game = max(game_stats, key=lambda game: game_stats[game][0])
            favorites.append(f"❤️ Favorite game: **{GAME_NAMES[favorite_game]}**")
        if profile_data["most_common_symbol"]:
            favorites.append(f"Lucky symbol {profile_data['most_common_symbol']}")
        if favorites:
            stat_lines.append(" · ".join(favorites))
        if first_played:
            since = datetime.strptime(first_played, "%Y-%m-%d").strftime("%b %d, %Y")
            stat_lines.append(f"📅 Playing since **{since}**")
        embed.add_field(name="📊 Stats", value="\n".join(stat_lines), inline=False)
        return embed

    def profile_card_data(target, profile_data) -> CardData:
        games, wins, losses, _, largest_win = profile_data["stats"] or (0, 0, 0, 0, 0)
        bj_wins, bj_losses, _, bj_largest_win = profile_data["blackjack"] or (0, 0, 0, 0)
        level, xp_into_level, level_span = level_progress(get_player_progress(target.id)[0])
        title = title_for_level(level)
        # Duels and crypto bets are only in the per-game stats, not in the old stats tables
        game_stats = get_game_stats(target.id)
        for game in ("duel", "crypto"):
            played, won, _ = game_stats.get(game, (0, 0, 0))
            games += played
            wins += won
            losses += played - won
        return CardData(
            name=display_name(target),
            title=title.name,
            accent=title.color.to_rgb(),
            level=level,
            xp_into_level=xp_into_level,
            level_span=level_span,
            balance=profile_data["balance"],
            rank=get_rank(target.id, crypto_prices()),
            games=games + bj_wins + bj_losses,
            win_rate=win_rate(wins + bj_wins, losses + bj_losses),
            best_win=max(largest_win, bj_largest_win),
            streak=get_daily_streak(target.id),
            earned_badges=get_badges(target.id),
        )

    async def read_avatar(target) -> bytes | None:
        """Download the avatar for this one card. It is never stored."""
        try:
            return await target.display_avatar.with_format("png").with_size(256).read()
        except (discord.DiscordException, ValueError):
            return None

    def member_since(user_id) -> str | None:
        first_played = get_player_progress(user_id)[1]
        return datetime.strptime(first_played, "%Y-%m-%d").strftime("%m/%y") if first_played else None

    async def draw_profile(target, profile_data, material: str | None = None,
                           effect: str | None = "worn") -> tuple[bytes, str]:
        """The player's VIP card in what they wear, or in the given material and effect (a /shop try-on)."""
        wearing = cosmetics.worn(target.id)
        data = profile_card_data(target, profile_data)
        avatar = await read_avatar(target)
        async with DRAW_SLOTS:
            return await asyncio.to_thread(
                render_vip_card, data, avatar, material or wearing["material"],
                wearing["effect"] if effect == "worn" else effect, member_since(target.id))

    client.draw_profile = draw_profile  # /shop draws try-ons with it

    @client.tree.command(name="profile", description="View a player's level, badges and stats")
    @app_commands.describe(user="The user to view (leave empty for yourself)")
    async def profile(interaction: discord.Interaction, user: discord.User = None):
        target = user or interaction.user
        if target.bot:
            await interaction.response.send_message("❌ Bots don't play games.", ephemeral=True)
            return

        profile_data = get_user_profile(target.id)
        if not profile_data["stats"] and not profile_data["blackjack"] and not get_game_stats(target.id):
            await interaction.response.send_message(f"{display_name(target)} hasn't played any games yet!", ephemeral=True)
            return

        # Downloading the avatar and drawing can take longer than Discord's 3 seconds.
        await interaction.response.defer()
        try:
            image, ext = await draw_profile(target, profile_data)
        except Exception:
            logger.exception("Failed to draw the profile card, sending text instead")
            await interaction.followup.send(embed=profile_embed(target, profile_data))
            return
        await interaction.followup.send(
            "Badge details: `/badges` · New looks for your card: `/shop`",
            file=discord.File(io.BytesIO(image), filename=f"profile.{ext}"),
        )

    @client.tree.command(name="badges", description="See every badge and how to earn it")
    @app_commands.describe(user="The user to view (leave empty for yourself)")
    async def badges(interaction: discord.Interaction, user: discord.User = None):
        target = user or interaction.user
        earned = get_badges(target.id)
        embed = discord.Embed(
            title=f"🏅 {display_name(target)}'s badges — {len(earned & BADGES_BY_ID.keys())} / {len(BADGES)}",
            description="\n".join(
                f"{badge.emoji if badge.id in earned else '🔒'} **{badge.name}** — {badge.description}"
                f" · {RARITY_MARKS[BADGE_RARITY[badge.id]]} +{fmt(badge_coins(badge.id))}"
                for badge in BADGES
            ),
            color=discord.Color.gold(),
        )
        embed.set_footer(text="🥉 common · 🥈 rare · 🥇 epic · 💎 legendary — each badge pays its coins once")
        await interaction.response.send_message(embed=embed, ephemeral=True)
