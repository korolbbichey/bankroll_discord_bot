"""
/quests: the day's three quests (and a Golden Quest, when one fell), or a new player's starter quests.
The rules are in bot/quests.py, the picture in bot/quest_card.py.
"""

import asyncio
import io
import logging
from datetime import datetime, timezone

import discord

from .. import advent, quests
from .advent import send_calendar
from ..config import QUEST_BONUS, QUEST_MIN_BET, WINTER_EVENT, badge_coins
from ..database import claim_quest_notice
from ..quest_card import BoardData, QuestView, StarterData, progress_text, render_board, render_starter
from ..utils import DRAW_SLOTS

logger = logging.getLogger(__name__)

REPLACE_ANSWERS = {
    "done": "✅ That quest is already done.",
    "used": "🔄 You've replaced a quest today already. New quests come at 00:00 UTC.",
    "golden": "🌟 A Golden Quest can't be replaced.",
    "none": "There's no such quest today.",
}


def reset_text(now: datetime | None = None) -> str:
    seconds = quests.seconds_to_reset(now)
    hours, minutes = divmod((seconds + 59) // 60, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def day_text(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return f"{now:%a, %b} {now.day}"


def board_data(user_id, now: datetime | None = None) -> BoardData | StarterData:
    starter = quests.starter_progress(user_id)
    if starter is not None:
        return StarterData([(quest.title, quest.command, done, reward) for quest, done, reward in starter],
                           badge_coins("fresh_start"), winter=WINTER_EVENT)
    states = quests.day_quests(user_id, quests.today(now))
    return BoardData(day_text(now), reset_text(now), [
        QuestView(state.slot, state.quest.title, state.progress, state.quest.goal, state.reward, state.done,
                  streak=state.quest.kind == "streak")
        for state in states.values()
    ], bonus=QUEST_BONUS, winter=WINTER_EVENT)


def fallback_text(data: BoardData | StarterData) -> str:
    """The same as text, if the picture can't be drawn."""
    if isinstance(data, StarterData):
        lines = ["🎓 **Getting started**"] + [f"{'✅' if done else '⬜'} {title} (`{command}`) · **+{reward}**"
                                              for title, command, done, reward in data.steps]
        return "\n".join(lines + [f"All five: Fresh Start badge +{data.badge_reward}"])
    lines = [f"📋 **Daily quests** · new ones in {data.reset}"]
    for quest in data.quests:
        mark = "✅" if quest.done else "🌟" if quest.tier == "golden" else "▫️"
        lines.append(f"{mark} {quest.title} · {progress_text(quest)} · **+{quest.reward:,}**")
    return "\n".join(lines + [f"All three: **+{data.bonus}**"])


def notice_text(data: BoardData | StarterData) -> str:
    """The quests shown after the first command of a day."""
    if isinstance(data, StarterData):
        return fallback_text(data) + "\nAny bet counts for these."
    return fallback_text(data) + f" · games with a bet of {QUEST_MIN_BET}+ count"


class ReplaceView(discord.ui.View):
    """Under the board: replace one of the day's quests (once a day). Only the owner of the board can press."""

    def __init__(self, user_id: int, data: BoardData):
        super().__init__(timeout=180)
        self.user_id = user_id
        replaced = quests.replaced_today(user_id)
        for quest in data.quests:
            if quest.tier == "golden":
                continue
            button = discord.ui.Button(label=f"Replace {quest.tier}", emoji="🔄", style=discord.ButtonStyle.secondary,
                                       disabled=replaced or quest.done)
            button.callback = self.replace_callback(quest.tier)
            self.add_item(button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("These are someone else's quests. See yours with `/quests`.",
                                                    ephemeral=True)
            return False
        return True

    def replace_callback(self, slot: str):
        async def callback(interaction: discord.Interaction):
            answer = quests.replace(self.user_id, slot)
            if answer != "ok":
                await interaction.response.send_message(REPLACE_ANSWERS[answer], ephemeral=True)
                return
            await interaction.response.defer()
            await send_board(interaction, edit=True)
        return callback


async def send_board(interaction: discord.Interaction, edit: bool = False):
    """Draw the player's quests and send them (or put them in place of the message the button was on)."""
    data = board_data(interaction.user.id)
    view = ReplaceView(interaction.user.id, data) if isinstance(data, BoardData) else None
    try:
        async with DRAW_SLOTS:
            png = await asyncio.to_thread(render_starter if isinstance(data, StarterData) else render_board, data)
    except Exception:
        logger.exception("Failed to draw the quests, sending text instead")
        png = None
    kwargs = {"view": view} if view else {}
    if png is None:
        if edit:
            await interaction.edit_original_response(content=fallback_text(data), attachments=[], **kwargs)
        else:
            await interaction.followup.send(fallback_text(data), **kwargs)
        return
    file = discord.File(io.BytesIO(png), filename="quests.png")
    if edit:
        await interaction.edit_original_response(content=None, attachments=[file], **kwargs)
    else:
        await interaction.followup.send(file=file, **kwargs)


class OpenBoardView(discord.ui.View):
    """
    Under the quests shown after the first command of the day: the picture, with the Replace buttons, and the
    winter calendar when a door is waiting.
    """

    def __init__(self, board: bool = True, calendar: bool = False):
        super().__init__(timeout=600)
        if not board:
            self.remove_item(self.open_board)
        if calendar:
            button = discord.ui.Button(label="Open the calendar", emoji="🎁", style=discord.ButtonStyle.success)
            button.callback = self.open_calendar
            self.add_item(button)

    @discord.ui.button(label="Open the board", emoji="📋", style=discord.ButtonStyle.secondary)
    async def open_board(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True, thinking=True)
        await send_board(interaction)

    async def open_calendar(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        await send_calendar(interaction)


def advent_line(user_id) -> str | None:
    """A line about a waiting door of the winter calendar, or None."""
    if not advent.can_open(user_id):
        return None
    if advent.phase() == "new_year":
        return "🎆 **Your New Year's door is open:** `/advent`"
    return "🎁 **Today's door of the winter calendar is waiting:** `/advent`"


async def maybe_show_quests(interaction: discord.Interaction):
    """
    The day's quests, privately, after a player's first command of a UTC day (not /quests itself): most players
    only ever use the games, so the quests come to them like /updates does.
    """
    if not interaction.response.is_done() or (interaction.command and interaction.command.name == "quests"):
        return
    try:
        user_id = interaction.user.id
        quests.ensure_player(user_id)
        if not claim_quest_notice(user_id, quests.today()):
            return
        data = board_data(user_id)
        board = not (isinstance(data, BoardData) and data.quests and all(quest.done for quest in data.quests))
        door = None if interaction.command and interaction.command.name == "advent" else advent_line(user_id)
        if not board and not door:
            return
        text = "\n\n".join(filter(None, [notice_text(data) if board else None, door]))
        await interaction.followup.send(text, view=OpenBoardView(board, door is not None), ephemeral=True)
    except Exception:
        logger.exception("Failed to show the day's quests")


def setup(client):
    @client.tree.command(name="quests", description="Today's three quests for coins, and a bonus for all three")
    async def quests_command(interaction: discord.Interaction):
        await interaction.response.defer(thinking=True)
        await send_board(interaction)
