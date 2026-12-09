"""
/advent: the winter calendar, with a button for today's door (or the New Year's door).
The rules are in bot/advent.py, the picture in bot/advent_card.py.
"""

import asyncio
import io
import logging
from datetime import datetime, timezone

import discord

from .. import advent, progression
from ..advent_card import AdventData, DoorView, render_advent
from ..config import ADVENT_FINAL_COINS, ADVENT_NEED
from ..database import has_advent_final
from ..utils import DRAW_SLOTS

logger = logging.getLogger(__name__)

ANSWERS = {
    "closed": "🎁 Today's door is closed: the calendar runs Dec 14 to 31.",
    "opened": "🎁 You've opened today's door already. The next one opens at 00:00 UTC.",
    "not_yet": "🎆 The New Year's door opens on Jan 1.",
    "short": f"🎆 The New Year's door needs {ADVENT_NEED} opened doors.",
    "claimed": "🎆 You've opened the New Year's door already. Happy New Year!",
    "over": "❄️ The winter calendar is over. See you next winter!",
}


def _days_text(days: int) -> str:
    return "tomorrow" if days == 1 else f"in {days} days"


def card_data(user_id, now: datetime | None = None) -> AdventData:
    now = now or datetime.now(timezone.utc)
    doors = [DoorView(state.day.day, state.state, state.door.kind, state.door.label)
             for state in advent.calendar(user_id, now)]
    opened = sum(door.state == "opened" for door in doors)
    note = None
    if advent.phase(now) == "doors":
        final_in = _days_text((advent.NEW_YEAR - now.date()).days)
    elif has_advent_final(user_id):
        final_in, note = "opened", "opened  ·  happy New Year!"
    elif opened >= ADVENT_NEED:
        final_in, note = "open now", "it's yours: press the button below"
    else:
        final_in = "closed"
        note = f"{opened} of {ADVENT_NEED} doors opened"
    return AdventData(f"{now:%a, %b} {now.day}", doors, ADVENT_NEED, ADVENT_FINAL_COINS, "Winter 2027", final_in, note)


def fallback_text(data: AdventData) -> str:
    """The calendar as text, if the picture can't be drawn."""
    marks = {"opened": "✅", "missed": "✖️", "today": "🎁", "locked": "▫️"}
    row = " ".join(f"{marks[door.state]}{door.day}" for door in data.doors)
    opened = sum(door.state == "opened" for door in data.doors)
    return (f"🎁 **Winter calendar** · {opened}/{len(data.doors)} opened\n{row}\n"
            f"🎆 Jan 1: **{data.final_coins:,}** coins + {data.final_badge} badge for {data.need}+ doors")


class OpenDoorView(discord.ui.View):
    """Under the calendar: open today's door, or the New Year's. Only the owner of the calendar can press."""

    def __init__(self, user_id: int, now: datetime | None = None):
        super().__init__(timeout=300)
        self.user_id = user_id
        new_year = advent.phase(now) == "new_year"
        today = (now or datetime.now(timezone.utc)).day
        button = discord.ui.Button(label="Open the New Year's door" if new_year else f"Open door {today}",
                                   emoji="🎆" if new_year else "🎁", style=discord.ButtonStyle.success)
        button.callback = self.open_door
        self.add_item(button)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("This is someone else's calendar. Open yours with `/advent`.",
                                                    ephemeral=True)
            return False
        return True

    async def open_door(self, interaction: discord.Interaction):
        result = advent.claim_new_year(self.user_id) if advent.phase() == "new_year" else advent.open_today(self.user_id)
        if isinstance(result, str):
            await interaction.response.send_message(ANSWERS[result], ephemeral=True)
            return
        await interaction.response.defer()
        await send_calendar(interaction, edit=True)
        await interaction.followup.send("\n".join(result.lines), ephemeral=True)
        if result.badges:
            await progression.send_notice(interaction, progression.record_badges(self.user_id, result.badges))


async def send_calendar(interaction: discord.Interaction, edit: bool = False):
    """Draw the player's calendar and send it (or put it in place of the message the button was on)."""
    user_id = interaction.user.id
    data = card_data(user_id)
    view = OpenDoorView(user_id) if advent.can_open(user_id) else None
    try:
        async with DRAW_SLOTS:
            png = await asyncio.to_thread(render_advent, data)
    except Exception:
        logger.exception("Failed to draw the advent calendar, sending text instead")
        png = None
    # an edit passes view=None too: it takes the button away once the door is open
    kwargs = {"view": view} if view or edit else {}
    if png is None:
        if edit:
            await interaction.edit_original_response(content=fallback_text(data), attachments=[], **kwargs)
        else:
            await interaction.followup.send(fallback_text(data), **kwargs)
        return
    file = discord.File(io.BytesIO(png), filename="advent.png")
    if edit:
        await interaction.edit_original_response(content=None, attachments=[file], **kwargs)
    else:
        await interaction.followup.send(file=file, **kwargs)


def setup(client):
    @client.tree.command(name="advent", description="The winter calendar: open a door a day, Dec 14 to 31")
    async def advent_command(interaction: discord.Interaction):
        current = advent.phase()
        if current in ("before", "over"):
            await interaction.response.send_message(
                "❄️ The winter calendar opens on Dec 14." if current == "before" else ANSWERS["over"], ephemeral=True)
            return
        await interaction.response.defer(thinking=True)
        await send_calendar(interaction)
