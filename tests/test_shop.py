import asyncio
from datetime import datetime, timezone

import pytest

import main
from bot import cosmetics
from bot.commands import shop
from bot.slots_gif import SKINS, render_skin_preview, skin_emoji
from bot.games.slots import log_line, shown

from conftest import make_interaction

RICH = 50_000
DEC = datetime(2026, 12, 20, tzinfo=timezone.utc)
FEB = datetime(2027, 2, 1, tzinfo=timezone.utc)


def test_every_item_has_a_look():
    from bot.vip_card import EFFECTS, MATERIALS
    looks = {"material": MATERIALS, "effect": EFFECTS, "skin": SKINS}
    for item in cosmetics.CATALOG.values():
        assert item.id in looks[item.kind], item.id
        assert bool(item.price) != (item.advent or item.id in cosmetics.DEFAULTS.values()), item.id


def test_winter_items_leave_the_shop_after_jan_7():
    winter = {item.id for item in cosmetics.CATALOG.values() if item.winter}
    assert winter <= {item.id for item in cosmetics.for_sale(DEC)}
    assert not winter & {item.id for item in cosmetics.for_sale(FEB)}
    assert not any(item.advent for item in cosmetics.for_sale(DEC)), "calendar finds are never sold"


def test_buy_takes_the_price_and_puts_it_on(db):
    db.set_balance(1, RICH)
    assert cosmetics.worn(1) == cosmetics.DEFAULTS
    assert cosmetics.buy(1, "gold_24k", DEC) == "ok"
    assert db.get_balance(1) == RICH - 3000
    assert cosmetics.worn(1)["material"] == "gold_24k"
    assert cosmetics.buy(1, "gold_24k", DEC) == "owned"
    assert db.get_balance(1) == RICH - 3000


def test_buy_refuses_what_is_not_sold_or_too_dear(db):
    assert cosmetics.buy(1, "christmas_eve", DEC) == "not_sold"
    assert cosmetics.buy(1, "winter_ice", FEB) == "not_sold"
    assert cosmetics.buy(1, "nope", DEC) == "not_sold"
    db.set_balance(1, 100)
    assert cosmetics.buy(1, "hologram", DEC) == "no_coins"
    assert db.get_balance(1) == 100 and "hologram" not in cosmetics.owned(1)


def test_buying_twice_at_once_costs_once(db):
    db.set_balance(1, RICH)
    assert db.buy_cosmetic(1, "carbon", 7500)
    assert not db.buy_cosmetic(1, "carbon", 7500)
    assert db.get_balance(1) == RICH - 7500


def test_wear_only_what_you_own(db):
    assert not cosmetics.wear(1, "hologram", "material")
    assert not cosmetics.wear(1, "classic", "material"), "a skin isn't a material"
    db.grant_cosmetic(1, "golden_snow", "advent")
    assert cosmetics.wear(1, "golden_snow", "effect")
    assert cosmetics.worn(1)["effect"] == "golden_snow"
    assert cosmetics.wear(1, None, "effect")
    assert cosmetics.worn(1)["effect"] is None
    assert cosmetics.wear(1, "black_steel", "material"), "the free looks can always be put back on"


def test_the_shop_shows_calendar_finds_only_to_their_owners(db):
    assert "christmas_eve" not in {item.id for item in shop.shown_items(1, DEC)}
    db.grant_cosmetic(1, "christmas_eve", "advent")
    assert "christmas_eve" in {item.id for item in shop.shown_items(1, DEC)}
    assert len(shop.shown_items(1, DEC)) <= 25, "a Discord select holds 25 options"


def test_skins_show_their_own_emoji_in_the_text():
    assert shown("⭐⭐⭐", "classic") == "⭐⭐⭐"
    assert shown("⭐⭐⭐", "lucky_neon") == "👑👑👑"
    assert "🎄" in log_line(1, [("Row 1", "💎💎💎", 50)], 500, 10, "winter")
    assert all(len(set(skin_emoji(skin).values())) == 6 for skin in SKINS), "every symbol looks different"


def test_shop_case_shows_what_the_player_has(db):
    db.set_balance(1, RICH)
    cosmetics.buy(1, "gold_24k")
    data = shop.case_data(1, "material", DEC)
    states = {item.id: item.state for item in data.items}
    assert states["gold_24k"] == "wearing" and states["black_steel"] == "owned" and states["carbon"] == "sale"
    assert data.balance == RICH - 3000
    from bot.shop_card import render_shop
    assert render_shop(data)[0][:4] == b"\x89PNG"
    effects = shop.case_data(1, "effect", DEC)
    image, ext = render_shop(effects)
    assert ext == "gif" and image[:6] == b"GIF89a", "the effects move on their shelf"


def test_shop_falls_back_to_text(db, monkeypatch):
    monkeypatch.setattr(shop, "render_shop", lambda data: 1 / 0)
    message = asyncio.run(shop.catalog(1))
    assert message["attachments"] == [] and "24K Gold" in message["embed"].fields[0].value


def test_skin_preview_is_a_png():
    assert render_skin_preview("treasure").startswith(b"\x89PNG")


@pytest.fixture
def bot():
    async def build():
        client = main.BankRollBot()
        main.economy.setup(client)
        shop.setup(client)
        return client
    return asyncio.run(build())


def test_shop_try_on_and_buy(bot, db):
    db.set_balance(1, RICH)
    async def go():
        interaction = make_interaction(1, done=False)
        await bot.tree.get_command("shop").callback(interaction)
        kwargs = interaction.followup.send.call_args.kwargs
        assert kwargs["ephemeral"] and kwargs["file"].filename == "shop.png"

        pick = make_interaction(1, done=False)
        pick.data = {"values": ["gold_24k"]}
        await kwargs["view"].pick(pick)
        shown_now = pick.edit_original_response.call_args.kwargs
        assert shown_now["attachments"][0].filename == "tryon.png"
        view = shown_now["view"]
        assert [b.label for b in view.children[1:]] == ["Buy · 3,000", "Back to materials"]

        press = make_interaction(1, done=False)
        await view.buy(press)
        after = press.response.edit_message.call_args.kwargs["view"]
        assert [b.label for b in after.children[1:]] == ["Back to materials"], "worn: nothing left to press"
        assert "yours" in press.followup.send.call_args.args[0]
    asyncio.run(go())
    assert cosmetics.worn(1)["material"] == "gold_24k"
    assert db.get_balance(1) == RICH - 3000


def test_shop_effect_try_on_is_a_gif_and_can_be_taken_off(bot, db):
    db.grant_cosmetic(1, "golden_snow", "advent")

    async def go():
        pick = make_interaction(1, done=False)
        pick.data = {"values": ["golden_snow"]}
        await shop.ShopView(bot, 1).pick(pick)
        kwargs = pick.edit_original_response.call_args.kwargs
        assert kwargs["attachments"][0].filename == "tryon.gif"
        view = kwargs["view"]
        assert view.children[1].label == "Wear"
        await view.wear(make_interaction(1, done=False))
        view = shop.ShopView(bot, 1, item=view.item, picture="tryon.gif")
        assert view.children[1].label == "Take off"
        await view.take_off(make_interaction(1, done=False))
    asyncio.run(go())
    assert cosmetics.worn(1)["effect"] is None


def test_shop_cases_switch_by_kind(bot, db):
    view = shop.ShopView(bot, 1)
    assert [b.label for b in view.children[1:]] == ["Materials", "Effects", "Slot skins"]
    assert view.children[1].disabled and not view.children[2].disabled
    assert {o.value for o in view.children[0].options} <= {i.id for i in cosmetics.CATALOG.values()
                                                          if i.kind == "material"}

    async def go():
        press = make_interaction(1, done=False)
        await view.children[3].callback(press)
        return press.edit_original_response.call_args.kwargs
    kwargs = asyncio.run(go())
    assert kwargs["attachments"][0].filename == "shop.png" and kwargs["embed"] is None
    skins = {o.value for o in kwargs["view"].children[0].options}
    assert {"classic", "lucky_neon", "treasure"} <= skins <= {"classic", "winter", "lucky_neon", "treasure"}
