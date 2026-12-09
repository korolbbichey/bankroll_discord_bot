"""
/shop: looks for the /profile card (materials and effects) and for the slot machine (skins).
The shop is a picture of a display case (bot/shop_card.py), one case per kind with buttons to switch between them.
Pick an item to try it on: the player sees their own card or machine in it, then buys or wears it. The rules are in bot/cosmetics.py. Everything here is private to the
player (ephemeral).
"""

import asyncio
import io
import logging
from datetime import datetime

import discord

from .. import cosmetics
from ..cosmetics import CATALOG, KINDS, WINTER_SHOP_UNTIL, Item
from ..database import get_balance, get_user_profile
from ..shop_card import ShelfItem, ShopCard, render_shop
from ..slots_gif import render_skin_preview
from ..utils import DRAW_SLOTS, fmt

logger = logging.getLogger(__name__)

KIND_ICONS = {"material": "🪪", "effect": "✨", "skin": "🎰"}
TABS = {"material": "Materials", "effect": "Effects", "skin": "Slot skins"}
KIND_NOTES = {
    "material": "what your `/profile` card is made of",
    "effect": "moves over your `/profile` card",
    "skin": "your `/slots` machine. Same odds, same pays: only the pictures change",
}
ANSWERS = {
    "owned": "You have it already. Press **Wear** to put it on.",
    "not_sold": "That isn't sold any more.",
}


def shown_items(user_id, now: datetime | None = None) -> list[Item]:
    """What a player sees in the shop: everything on sale, plus what they own (calendar finds, the free looks)."""
    owned = cosmetics.owned(user_id)
    on_sale = {item.id for item in cosmetics.for_sale(now)}
    return [item for item in CATALOG.values() if item.id in on_sale or item.id in owned]


def status(item: Item, owned: set[str], worn: dict) -> str:
    if worn.get(item.kind) == item.id:
        return "wearing"
    if item.id in owned:
        return "owned"
    return f"{fmt(item.price)} coins"


def case_data(user_id, kind: str = "material", now: datetime | None = None) -> ShopCard:
    owned, worn = cosmetics.owned(user_id), cosmetics.worn(user_id)
    items = []
    for item in shown_items(user_id, now):
        if item.kind != kind:
            continue
        state = status(item, owned, worn)
        items.append(ShelfItem(item.id, item.name, item.price, state if state in ("wearing", "owned") else "sale",
                               item.winter and item.id not in owned))
    return ShopCard(get_balance(user_id), kind, items, f"{WINTER_SHOP_UNTIL:%b} {WINTER_SHOP_UNTIL.day}")


async def catalog(user_id, kind: str = "material") -> dict:
    """The shop's message: one display case as a picture, or the whole list as text if it can't be drawn."""
    try:
        async with DRAW_SLOTS:
            image, ext = await asyncio.to_thread(render_shop, case_data(user_id, kind))
    except Exception:
        logger.exception("Failed to draw the shop, sending text instead")
        return {"embed": catalog_embed(user_id), "attachments": []}
    # a picture on its own, not in an embed: Discord shows it bigger
    return {"embed": None, "attachments": [discord.File(io.BytesIO(image), filename=f"shop.{ext}")]}


def catalog_embed(user_id, now: datetime | None = None) -> discord.Embed:
    owned, worn = cosmetics.owned(user_id), cosmetics.worn(user_id)
    embed = discord.Embed(
        title="🛍️ Shop",
        description="Pick something below to try it on. Only you see the try-on.",
        color=discord.Color.gold(),
    )
    for kind, title in KINDS.items():
        lines = []
        for item in shown_items(user_id, now):
            if item.kind != kind:
                continue
            note = status(item, owned, worn)
            if item.winter and item.id not in owned:
                note += f" · ❄️ until {WINTER_SHOP_UNTIL:%b} {WINTER_SHOP_UNTIL.day}"
            elif item.advent:
                note += " · 🎁 from the calendar"
            lines.append(f"**{item.name}** · {note}")
        embed.add_field(name=f"{KIND_ICONS[kind]} {title}: {KIND_NOTES[kind]}", value="\n".join(lines), inline=False)
    embed.set_footer(text=f"Balance: {fmt(get_balance(user_id))} coins")
    return embed


def item_embed(user_id, item: Item, filename: str | None) -> discord.Embed:
    owned, worn = cosmetics.owned(user_id), cosmetics.worn(user_id)
    note = status(item, owned, worn)
    embed = discord.Embed(
        title=f"{KIND_ICONS[item.kind]} {item.name}",
        description=f"{KINDS[item.kind]}: {KIND_NOTES[item.kind]}.\n"
                    + ("You're wearing it." if note == "wearing" else "You own it." if note == "owned"
                       else f"Price: **{note}**"),
        color=discord.Color.gold(),
    )
    if filename:
        embed.set_image(url=f"attachment://{filename}")
    embed.set_footer(text=f"Balance: {fmt(get_balance(user_id))} coins")
    return embed


async def draw_try_on(client, user: discord.abc.User, item: Item) -> discord.File:
    """The player's own card or machine in the item."""
    if item.kind == "skin":
        async with DRAW_SLOTS:
            image, ext = await asyncio.to_thread(render_skin_preview, item.id), "png"
    elif item.kind == "material":
        image, ext = await client.draw_profile(user, get_user_profile(user.id), material=item.id)
    else:
        image, ext = await client.draw_profile(user, get_user_profile(user.id), effect=item.id)
    return discord.File(io.BytesIO(image), filename=f"tryon.{ext}")


class ShopView(discord.ui.View):
    """
    Under a display case: the item picker for that case's kind and buttons for the other cases.
    Under a try-on: Buy / Wear / Take off for the item, and a button back to its case.
    """

    def __init__(self, client, user_id: int, kind: str = "material", item: Item | None = None,
                 picture: str | None = None):
        super().__init__(timeout=600)
        self.client, self.user_id, self.item, self.picture = client, user_id, item, picture
        self.kind = item.kind if item else kind
        owned, worn = cosmetics.owned(user_id), cosmetics.worn(user_id)
        picker = discord.ui.Select(placeholder=f"Try on: {TABS[self.kind].lower()}", options=[
            discord.SelectOption(label=option.name, value=option.id, emoji=KIND_ICONS[option.kind],
                                 description=status(option, owned, worn),
                                 default=item is not None and option.id == item.id)
            for option in shown_items(user_id) if option.kind == self.kind
        ])
        picker.callback = self.pick
        self.add_item(picker)
        if item is None:
            for tab, label in TABS.items():
                self.button(label, KIND_ICONS[tab],
                            discord.ButtonStyle.primary if tab == self.kind else discord.ButtonStyle.secondary,
                            self.switch(tab), disabled=tab == self.kind)
            return
        if item.id not in owned:
            self.button(f"Buy · {fmt(item.price)}", "🛒", discord.ButtonStyle.success, self.buy)
        elif worn.get(item.kind) != item.id:
            self.button("Wear", "👕", discord.ButtonStyle.primary, self.wear)
        elif item.kind == "effect":
            self.button("Take off", None, discord.ButtonStyle.secondary, self.take_off)
        self.button(f"Back to {TABS[self.kind].lower()}", None, discord.ButtonStyle.secondary, self.back)

    def button(self, label, emoji, style, callback, disabled: bool = False):
        button = discord.ui.Button(label=label, emoji=emoji, style=style, disabled=disabled)
        button.callback = callback
        self.add_item(button)

    def switch(self, kind: str):
        async def callback(interaction: discord.Interaction):
            await self.show_case(interaction, kind)
        return callback

    async def show_case(self, interaction: discord.Interaction, kind: str):
        await interaction.response.defer()
        await interaction.edit_original_response(**await catalog(self.user_id, kind),
                                                 view=ShopView(self.client, self.user_id, kind))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Open your own shop with `/shop`.", ephemeral=True)
            return False
        return True

    async def pick(self, interaction: discord.Interaction):
        item = CATALOG[interaction.data["values"][0]]
        await interaction.response.defer()
        try:
            file = await draw_try_on(self.client, interaction.user, item)
        except Exception:
            logger.exception("Failed to draw a shop try-on")
            file = None
        await interaction.edit_original_response(
            embed=item_embed(self.user_id, item, file.filename if file else None),
            attachments=[file] if file else [],
            view=ShopView(self.client, self.user_id, item=item, picture=file.filename if file else None))

    async def refresh(self, interaction: discord.Interaction):
        """Show the item's new state (bought, worn); the try-on picture stays."""
        await interaction.response.edit_message(embed=item_embed(self.user_id, self.item, self.picture),
                                                view=ShopView(self.client, self.user_id, item=self.item,
                                                              picture=self.picture))

    async def buy(self, interaction: discord.Interaction):
        result = cosmetics.buy(self.user_id, self.item.id)
        if result == "no_coins":
            await interaction.response.send_message(
                f"❌ **{self.item.name}** costs {fmt(self.item.price)} coins and you have "
                f"{fmt(get_balance(self.user_id))}.", ephemeral=True)
            return
        if result != "ok":
            await interaction.response.send_message(ANSWERS[result], ephemeral=True)
            return
        await self.refresh(interaction)
        where = "`/slots`" if self.item.kind == "skin" else "`/profile`"
        await interaction.followup.send(f"✅ **{self.item.name}** is yours and you're wearing it. See it in {where}.",
                                        ephemeral=True)

    async def wear(self, interaction: discord.Interaction):
        if not cosmetics.wear(self.user_id, self.item.id, self.item.kind):
            await interaction.response.send_message("You don't own that yet.", ephemeral=True)
            return
        await self.refresh(interaction)

    async def take_off(self, interaction: discord.Interaction):
        cosmetics.wear(self.user_id, None, "effect")
        await self.refresh(interaction)

    async def back(self, interaction: discord.Interaction):
        await self.show_case(interaction, self.kind)


def setup(client):
    @client.tree.command(name="shop", description="New looks for your profile card and slot machine")
    async def shop(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        message = await catalog(interaction.user.id)
        files = message.pop("attachments")  # a new message takes files, an edit takes attachments
        if files:
            message["file"] = files[0]
        if message["embed"] is None:
            del message["embed"]
        await interaction.followup.send(**message, view=ShopView(client, interaction.user.id), ephemeral=True)
