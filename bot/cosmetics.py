"""
Looks a player can buy in /shop and wear: a material for the /profile card, an effect on it, a skin for the slot
machine. Every player has the defaults (Black Steel, no effect, the classic machine) for free. Winter items are sold
only until WINTER_SHOP_UNTIL; advent items are never sold, only found behind a door of /advent.

What a player owns is in the cosmetics table, what they wear in cosmetics_worn: one item per kind.
"""

from dataclasses import dataclass
from datetime import date, datetime, timezone

from .database import buy_cosmetic, get_cosmetics, get_worn, wear_cosmetic

WINTER_SHOP_UNTIL = date(2027, 1, 7)
KINDS = {"material": "Card material", "effect": "Card effect", "skin": "Slot skin"}
DEFAULTS = {"material": "black_steel", "effect": None, "skin": "classic"}


@dataclass(frozen=True)
class Item:
    id: str
    kind: str        # material, effect or skin
    name: str
    price: int = 0   # 0: not sold
    winter: bool = False
    advent: bool = False


CATALOG = {item.id: item for item in [
    Item("black_steel", "material", "Black Steel"),
    Item("gold_24k", "material", "24K Gold", 3_000),
    Item("rose_gold", "material", "Rose Gold", 3_000),
    Item("carbon", "material", "Carbon", 7_500),
    Item("marble", "material", "Carrara Marble", 7_500),
    Item("hologram", "material", "Hologram", 20_000),
    Item("winter_ice", "material", "Winter Ice", 4_000, winter=True),
    Item("christmas_eve", "material", "Christmas Eve", advent=True),
    Item("snowfall", "effect", "Snowfall", 1_500, winter=True),
    Item("embers", "effect", "Embers", 2_000),
    Item("gold_sparkle", "effect", "Gold Sparkle", 2_000),
    Item("confetti", "effect", "Confetti", 6_000),
    Item("money_rain", "effect", "Money Rain", 6_000),
    Item("northern_lights", "effect", "Northern Lights", 15_000),
    Item("golden_snow", "effect", "Golden Snow", advent=True),
    Item("classic", "skin", "Classic"),
    Item("winter", "skin", "Winter", 2_500, winter=True),
    Item("lucky_neon", "skin", "Lucky Neon", 4_000),
    Item("treasure", "skin", "Treasure", 4_000),
]}


def _today(now: datetime | None) -> date:
    return (now or datetime.now(timezone.utc)).date()


def for_sale(now: datetime | None = None) -> list[Item]:
    """What the shop sells today, by kind and price."""
    winter_on = _today(now) <= WINTER_SHOP_UNTIL
    return [item for item in CATALOG.values() if item.price and (winter_on or not item.winter)]


def owned(user_id) -> set[str]:
    """Everything the player can wear: the defaults and what they bought or found."""
    return get_cosmetics(user_id) | {item for item in DEFAULTS.values() if item}


def worn(user_id) -> dict[str, str | None]:
    """What the player wears, one item (or None for no effect) per kind."""
    return DEFAULTS | get_worn(user_id)


def buy(user_id, item_id: str, now: datetime | None = None) -> str:
    """Buy and put on an item: ok, owned, not_sold or no_coins."""
    item = CATALOG.get(item_id)
    if item is None or item not in for_sale(now):
        return "not_sold"
    if item_id in owned(user_id):
        return "owned"
    if not buy_cosmetic(user_id, item_id, item.price):
        return "no_coins"
    wear_cosmetic(user_id, item.kind, item_id)
    return "ok"


def wear(user_id, item_id: str | None, kind: str) -> bool:
    """Put on an owned item (None takes the effect off). False if the player doesn't own it."""
    if item_id is not None and (item_id not in owned(user_id) or CATALOG[item_id].kind != kind):
        return False
    wear_cosmetic(user_id, kind, item_id)
    return True
