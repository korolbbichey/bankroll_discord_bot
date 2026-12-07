"""
Admin commands for the BankRoll Discord Bot.

Balances are global across every server the bot is in, so these commands are
restricted to the bot owner(s), not to server administrators. They are only
registered in ADMIN_GUILD_ID, so nobody else even sees them.
"""

import asyncio
import logging
import os
import shutil
import tempfile

import discord
from discord import app_commands

from .. import backup, markets
from ..config import BACKUP_DM_DAYS, OWNER_IDS, ADMIN_GUILD_ID
from ..database import (count_player_data, credit, delete_user, try_debit, get_balance, get_bot_stats, get_feedback,
                        get_player_report, set_balance)
from .feedback import KINDS
from .work import rank_for
from ..progression import BADGES, BADGES_BY_ID, level_for_xp, record_badges
from ..utils import display_name, fmt

logger = logging.getLogger(__name__)

Amount = app_commands.Range[int, 1, 1_000_000_000]
RESTORE_MAX_BYTES = 25 * 1024 * 1024
GAMES = {"slots": "🎰 Slots", "coinflip": "🪙 Coinflip", "blackjack": "🃏 Blackjack", "roulette": "🎡 Roulette",
         "duel": "⚔️ Duels", "crypto": "📈 Crypto"}


def markets_text(stats: dict, prices: dict[str, float]) -> str:
    """The portfolio part of /admin stats. A symbol without a live price is valued at what was paid for it."""
    held = sorted(((coin, amount * prices[coin] if coin in prices else cost, holders)
                   for coin, amount, cost, holders in stats["holdings"]), key=lambda row: -row[1])
    worth = sum(value for _, value, _ in held)
    paid = sum(cost for _, _, cost, _ in stats["holdings"])
    lines = [f"Holding now: **{stats['holders']}** players · worth **{fmt(round(worth))}**"
             + (f" (paid {fmt(round(paid))}, {(worth / paid - 1) * 100:+.1f}%)" if paid else "")]
    if held:
        lines.append("Most held: " + " · ".join(f"{coin} {fmt(round(value))} ({holders})"
                                                 for coin, value, holders in held[:4]))
    lines.append(f"Trades, last 7 days: **{fmt(stats['trades'])}** by {stats['traders']} players · "
                 f"volume {fmt(stats['volume'])} · fees {fmt(stats['fees'])}")
    lines.append(f"Trades today: **{fmt(stats['trades_today'])}** · ever traded: {stats['ever_traded']} players")
    return "\n".join(lines)


class DeleteUserView(discord.ui.View):
    """Delete or Cancel for a player's data. Only the owner who asked can press, and only once."""

    def __init__(self, owner_id: int, user_id: int, label: str):
        super().__init__(timeout=300)
        self.owner_id, self.user_id, self.label = owner_id, user_id, label
        self.used = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.owner_id or self.used:
            await interaction.response.send_message("This isn't waiting for you.", ephemeral=True)
            return False
        self.used = True
        self.stop()
        return True

    @discord.ui.button(label="Delete everything", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _):
        deleted = delete_user(self.user_id)
        logger.warning("%s deleted the data of %s (%d): %s", interaction.user, self.label, self.user_id, deleted)
        await interaction.response.edit_message(content=(
            f"🗑️ Deleted **{sum(deleted.values()):,}** rows about {self.label}. Backups still holding them are "
            f"deleted within {BACKUP_DM_DAYS} days."), embed=None, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _):
        await interaction.response.edit_message(content="👍 Nothing was deleted.", embed=None, view=None)


class RestoreView(discord.ui.View):
    """Restore or Cancel under a checked backup. Only the owner who asked can press, and only once."""

    def __init__(self, user_id: int, checked: "backup.CheckedBackup", folder: str):
        super().__init__(timeout=300)
        self.user_id, self.checked, self.folder = user_id, checked, folder
        self.used = False

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id or self.used:
            await interaction.response.send_message("This restore isn't waiting for you.", ephemeral=True)
            return False
        self.used = True
        self.stop()
        return True

    async def on_timeout(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    @discord.ui.button(label="Restore", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, _):
        await interaction.response.edit_message(content="⏳ Restoring…", embed=None, view=None)
        try:
            saved = await asyncio.to_thread(backup.restore, self.checked)
        except Exception as error:
            logger.exception("Restoring a backup failed")
            await interaction.edit_original_response(content=f"❌ The restore failed: {error}")
            return
        finally:
            shutil.rmtree(self.folder, ignore_errors=True)
        logger.warning("%s restored a database backup (%d players); the old one is %s", interaction.user,
                       self.checked.players, saved)
        await interaction.edit_original_response(content=(
            f"✅ Restored: **{fmt(self.checked.players)}** players. The database from before is saved as "
            f"`{os.path.basename(saved)}` next to the other backups on the volume."))

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, _):
        shutil.rmtree(self.folder, ignore_errors=True)
        await interaction.response.edit_message(content="👍 Nothing was changed.", embed=None, view=None)


def setup(client):
    """Setup admin commands."""
    if ADMIN_GUILD_ID is None:
        logger.warning("ADMIN_GUILD_ID is not set, /admin commands are disabled.")
        return

    admin = app_commands.Group(
        name="admin",
        description="Bot owner tools",
        guild_ids=[ADMIN_GUILD_ID],
        default_permissions=discord.Permissions(administrator=True),
        # Never available through User Install or in DMs, unlike the public commands.
        allowed_installs=app_commands.AppInstallationType(guild=True, user=False),
        allowed_contexts=app_commands.AppCommandContext(guild=True, dm_channel=False, private_channel=False),
    )

    @admin.command(name="give", description="Add coins to a player")
    @app_commands.describe(user="Player", amount="Amount to add")
    async def give(interaction: discord.Interaction, user: discord.User, amount: Amount):
        new_balance = credit(user.id, amount)
        logger.info("%s gave %d to %s", interaction.user, amount, user.id)
        await interaction.response.send_message(f"✅ Gave 💰 {fmt(amount)} to {user.mention}. New balance: 💰 {fmt(new_balance)}", ephemeral=True)

    @admin.command(name="take", description="Remove coins from a player")
    @app_commands.describe(user="Player", amount="Amount to remove")
    async def take(interaction: discord.Interaction, user: discord.User, amount: Amount):
        if not try_debit(user.id, amount):
            await interaction.response.send_message(f"❌ {user.mention} only has 💰 {fmt(get_balance(user.id))}.", ephemeral=True)
            return
        logger.info("%s took %d from %s", interaction.user, amount, user.id)
        await interaction.response.send_message(f"✅ Took 💰 {fmt(amount)} from {user.mention}. New balance: 💰 {fmt(get_balance(user.id))}", ephemeral=True)

    @admin.command(name="set", description="Set a player's balance to an exact amount")
    @app_commands.describe(user="Player", amount="New balance")
    async def set_(interaction: discord.Interaction, user: discord.User, amount: app_commands.Range[int, 0, 1_000_000_000]):
        set_balance(user.id, amount)
        logger.info("%s set balance of %s to %d", interaction.user, user.id, amount)
        await interaction.response.send_message(f"✅ {user.mention}'s balance is now 💰 {fmt(amount)}", ephemeral=True)

    async def badge_choices(interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
        text = current.lower()
        return [app_commands.Choice(name=f"{b.emoji} {b.name} — {b.description}"[:100], value=b.id)
                for b in BADGES if text in b.name.lower() or text in b.id][:25]

    @admin.command(name="badge", description="Give a player a badge they earned but didn't get (pays its reward)")
    @app_commands.describe(user="Player", badge="Badge to give")
    @app_commands.autocomplete(badge=badge_choices)
    async def give_badge(interaction: discord.Interaction, user: discord.User, badge: str):
        if badge not in BADGES_BY_ID:
            await interaction.response.send_message("❌ No such badge. Pick one from the list.", ephemeral=True)
            return
        found = BADGES_BY_ID[badge]
        progress = record_badges(user.id, [badge])
        if not progress.new_badges:
            await interaction.response.send_message(f"ℹ️ {user.mention} already has {found.emoji} {found.name}.",
                                                    ephemeral=True)
            return
        logger.info("%s gave badge %s to %s", interaction.user, badge, user.id)
        await interaction.response.send_message(
            f"✅ Gave {found.emoji} **{found.name}** to {user.mention} with its reward of 💰 {fmt(progress.coins)}. "
            f"New balance: 💰 {fmt(get_balance(user.id))}", ephemeral=True)

    @admin.command(name="stats", description="Players, retention, popular games and the biggest coin movements")
    async def stats(interaction: discord.Interaction):
        data = get_bot_stats()
        embed = discord.Embed(title="📊 Bankroll stats", color=discord.Color.blurple())

        rate = f"{data['returned'] / data['cohort'] * 100:.0f}%" if data["cohort"] else "—"
        embed.add_field(name="👥 Players", value=(
            f"Accounts: **{fmt(data['accounts'])}**\n"
            f"Never played a game: **{fmt(data['never_played'])}**\n"
            f"New players who came back later: **{rate}** ({data['returned']} of {data['cohort']}, last 7 days)\n"
            f"Old players who played this week: **{fmt(data['veterans_back'])}**"
        ), inline=False)

        embed.add_field(name="📅 Last 7 days (UTC)", value="\n".join(
            f"`{d['day'][5:]}` new **{d['new']}** · active **{d['active']}** · games **{fmt(d['games'])}**"
            f" · bets **{fmt(d['wagered'])}** · house {-d['net']:+,}"
            for d in data["days"]
        ), inline=False)

        top_levels = "\n".join(
            f"Lv **{level_for_xp(xp)}** — {name or user_id} ({fmt(xp)} XP)" for user_id, name, xp in data["top_xp"]
        ) or "Nobody yet"
        top_work = "\n".join(
            f"**{rank_for(shifts)[0]}** — {name or user_id} ({fmt(shifts)} shifts)"
            for user_id, name, shifts in data["top_shifts"]
        ) or "Nobody yet"
        embed.add_field(name="🏆 Highest levels", value=top_levels, inline=True)
        embed.add_field(name="💼 Highest /work ranks", value=top_work, inline=True)

        embed.add_field(name="🎮 Games, last 7 days (the 7 before)", value="\n".join(
            f"{GAMES.get(game, game)}: **{players}** players ({before_players}) · {fmt(games)} games ({fmt(before_games)})"
            for game, players, games, before_players, before_games in data["games_week"]
        ) or "No games yet", inline=False)

        embed.add_field(name="💼 Markets", value=markets_text(data["markets"], markets.prices()), inline=False)

        embed.add_field(name="🎮 Games, all time", value="\n".join(
            f"{game}: **{fmt(total)}** games · {fmt(players)} players · players' net {net:+,}"
            for game, total, players, net in data["games"]
        ) or "No data yet", inline=False)

        embed.add_field(name="💰 Biggest coin movements", value="\n".join(
            f"`{at[5:]}` {name or user_id} — {kind} **+{fmt(amount)}**" + (f" ({detail})" if detail else "")
            for at, user_id, name, kind, amount, detail in data["events"]
        ) or "None logged yet", inline=False)
        storage = backup.storage_report()
        embed.add_field(name="🗄️ Storage", value=(
            f"Database **{backup.size_text(storage['database'])}** · WAL {backup.size_text(storage['wal'])} · "
            f"backups {storage['backups']} ({backup.size_text(storage['backups_size'])})\n"
            f"Disk {backup.size_text(storage['disk_used'])} of {backup.size_text(storage['disk_total'])} used"
        ), inline=False)
        embed.set_footer(text="Bets = coins wagered (turnover), house = what the bot won from players that day. "
                              "Bets are counted from Nov 14 onward.")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @admin.command(name="player", description="One player's results: every game, and the last 7 days")
    @app_commands.describe(user="The player")
    async def player(interaction: discord.Interaction, user: discord.User):
        data = get_player_report(user.id)
        title, _ = rank_for(data["shifts"])
        embed = discord.Embed(title=f"🔎 {display_name(user)}", color=discord.Color.blurple(), description=(
            f"💰 Balance **{fmt(data['balance'])}** · Lv **{level_for_xp(data['xp'])}** ({fmt(data['xp'])} XP)\n"
            f"💼 {title} · {fmt(data['shifts'])} shifts"
            + (f"\n📅 First game recorded on {data['first_played']}" if data["first_played"] else "")
        ))
        embed.add_field(name="🎮 Games (since Oct 30)", value="\n".join(
            f"{GAMES.get(game, game)}: **{fmt(total)}** games · {wins / total * 100:.0f}% won · net **{net:+,}**"
            for game, total, wins, net in data["games"] if total
        ) or "No games yet", inline=False)
        if data["blackjack"]:
            wins, losses, won_total, best = data["blackjack"]
            embed.add_field(name="🃏 Blackjack, all time", value=(
                f"{fmt(wins)} wins · {fmt(losses)} losses (pushes not counted) · "
                f"won **{fmt(won_total)}** in total · best **+{fmt(best)}**"
            ), inline=False)
        embed.add_field(name="📅 Last 7 days (UTC)", value="\n".join(
            f"`{d['day'][5:]}` **{d['games']}** games · bets **{fmt(d['wagered'])}** · net **{d['net']:+,}**"
            + (" (" + ", ".join(f"{GAMES.get(game, game).split()[0]} {net:+,}" for game, net in d["by_game"]) + ")"
               if d["by_game"] else "")
            for d in data["days"]
        )[:1024] or "No games in the last 7 days", inline=False)
        embed.set_footer(text="Net = coins won minus coins bet. Bets per day are known from Nov 14, "
                              "the split by game from Nov 24.")
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @admin.command(name="feedback", description="The latest ideas and bug reports from /feedback")
    async def feedback_list(interaction: discord.Interaction):
        rows = get_feedback(10)
        embed = discord.Embed(title="📬 Latest feedback", color=discord.Color.blurple())
        for number, at, user_id, name, kind, place, message in rows:
            embed.add_field(name=f"{KINDS.get(kind, kind)} #{number} · {at[5:16].replace('T', ' ')} · {name or user_id}",
                            value=f"{message[:900]}\n*`{user_id}` · {place}*", inline=False)
        if not rows:
            embed.description = "No feedback yet."
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @admin.command(name="delete_user", description="Delete everything stored about a player (a privacy request)")
    @app_commands.describe(user="The player, or their ID if they left every server the bot is in")
    async def delete_user_command(interaction: discord.Interaction, user: discord.User):
        found = count_player_data(user.id)
        label = f"{display_name(user)} (`{user.id}`)"
        if not found:
            await interaction.response.send_message(f"ℹ️ Nothing is stored about {label}.", ephemeral=True)
            return
        embed = discord.Embed(title="🗑️ Delete this player's data?", color=discord.Color.red(), description=(
            f"{label}: **{sum(found.values()):,}** rows in {len(found)} tables\n"
            + "\n".join(f"`{table}` {count:,}" for table, count in sorted(found.items()))
            + "\n\nTheir coins, levels, badges and stats are gone for good. Coins they sent with /pay stay with "
              "whoever got them."))
        await interaction.response.send_message(embed=embed, view=DeleteUserView(interaction.user.id, user.id, label),
                                                ephemeral=True)

    @admin.command(name="restore", description="Replace the database with a backup from the backup DMs")
    @app_commands.describe(file="The .db.gz file from a backup DM")
    async def restore(interaction: discord.Interaction, file: discord.Attachment):
        if file.size > RESTORE_MAX_BYTES:
            await interaction.response.send_message(
                f"❌ That file is {backup.size_text(file.size)}, too big to be a backup of this bot.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True, thinking=True)
        folder = tempfile.mkdtemp(prefix="restore-")
        try:
            checked = await asyncio.to_thread(backup.check_backup, await file.read(), folder)
        except backup.BadBackup as error:
            shutil.rmtree(folder, ignore_errors=True)
            await interaction.followup.send(f"❌ {error} Nothing was changed.", ephemeral=True)
            return
        now = backup.storage_report()
        embed = discord.Embed(title="🗄️ Restore this backup?", color=discord.Color.orange(), description=(
            f"**{file.filename}**\n"
            f"Players: **{fmt(checked.players)}** · coins in balances: **{fmt(checked.total_coins)}**"
            + (f" · last games on {checked.last_activity}" if checked.last_activity else "") + "\n\n"
            f"It replaces everything in the current database ({backup.size_text(now['database'])}): balances, "
            "levels, badges, holdings. Whatever happened since this backup is lost, but the current database "
            "is saved first as a *before-restore* backup, so this can be undone the same way."))
        await interaction.followup.send(embed=embed, view=RestoreView(interaction.user.id, checked, folder),
                                        ephemeral=True)

    async def owner_only(interaction: discord.Interaction) -> bool:
        # A False result raises CheckFailure, which the tree error handler reports to the user.
        return interaction.user.id in OWNER_IDS or await client.is_owner(interaction.user)

    admin.interaction_check = owner_only
    client.tree.add_command(admin)
