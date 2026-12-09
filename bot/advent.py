"""
The winter calendar (/advent): one door a day from ADVENT_FIRST to ADVENT_LAST (UTC). A door can only be opened on
its own day: a missed day is gone. Most doors hold coins, rising toward New Year; a few hold a Golden Quest for the
day, a look for the profile card that the shop never sells, or a badge. Players who opened ADVENT_NEED doors open
the New Year's door from Jan 1 until ADVENT_CLAIM_UNTIL: ADVENT_FINAL_COINS and the Winter 2027 badge.
The picture is in bot/advent_card.py, the command in bot/commands/advent.py.
"""

import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from . import quests
from .config import (ADVENT_CLAIM_UNTIL, ADVENT_FINAL_COINS, ADVENT_FIRST, ADVENT_GOLDEN_FALLBACK, ADVENT_LAST,
                     ADVENT_NEED)
from .database import (add_quest_day, claim_advent_final, credit, get_advent_doors, grant_cosmetic, has_advent_final,
                       open_advent_door, record_coin_event)


@dataclass(frozen=True)
class Door:
    kind: str          # coins, golden, material, effect (for the /profile card) or badge
    coins: int = 0
    item: str = ""     # a cosmetic's id, or the badge's id
    label: str = ""    # what the open door shows


def _coins(amount: int) -> Door:
    return Door("coins", amount, label=f"+{amount:,}")


# Coins rise toward New Year; Christmas Day is the big one. 4,000 coins in all, plus the special doors.
DOORS = {
    14: _coins(150), 15: _coins(150), 16: _coins(200), 17: _coins(200),
    18: Door("golden", label="Golden Quest"),
    19: _coins(250), 20: _coins(250),
    21: Door("material", item="christmas_eve", label="Christmas Eve"),
    22: _coins(300), 23: _coins(300),
    24: Door("effect", item="golden_snow", label="Golden Snow"),
    25: _coins(500), 26: _coins(350), 27: _coins(400),
    28: Door("golden", label="Golden Quest"),
    29: _coins(450), 30: _coins(500),
    31: Door("badge", item="advent_2026", label="Advent badge"),
}


def _day(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


FIRST, LAST, CLAIM_UNTIL = _day(ADVENT_FIRST), _day(ADVENT_LAST), _day(ADVENT_CLAIM_UNTIL)
NEW_YEAR = LAST + timedelta(days=1)


def days() -> list[date]:
    return [FIRST + timedelta(days=i) for i in range((LAST - FIRST).days + 1)]


def _today(now: datetime | None) -> date:
    return (now or datetime.now(timezone.utc)).date()


def phase(now: datetime | None = None) -> str:
    """before, doors (the calendar is on), new_year (the New Year's door is open) or over."""
    today = _today(now)
    if today < FIRST:
        return "before"
    if today <= LAST:
        return "doors"
    return "new_year" if today <= CLAIM_UNTIL else "over"


@dataclass
class DoorState:
    day: date
    door: Door
    state: str   # opened, missed, today or locked


def calendar(user_id, now: datetime | None = None) -> list[DoorState]:
    today = _today(now)
    opened = get_advent_doors(user_id)
    states = []
    for day in days():
        if day.isoformat() in opened:
            state = "opened"
        elif day < today:
            state = "missed"
        elif day == today:
            state = "today"
        else:
            state = "locked"
        states.append(DoorState(day, DOORS[day.day], state))
    return states


def opened_count(user_id) -> int:
    first, last = FIRST.isoformat(), LAST.isoformat()
    return sum(first <= day <= last for day in get_advent_doors(user_id))


@dataclass
class Opened:
    """What a door gave. Coins are already credited; badges are for progression.record_badges."""
    door: Door
    coins: int = 0
    lines: list[str] = field(default_factory=list)
    badges: list[str] = field(default_factory=list)


def _golden(user_id, day: str, opened: Opened):
    """Put a Golden Quest on today's board, or coins when there can't be one today."""
    states = quests.day_quests(user_id, day)  # given out first, so the day's regular quests aren't lost
    if not states or "golden" in states:
        opened.coins += ADVENT_GOLDEN_FALLBACK
        why = "finish your starter quests first" if not states else "you already have one today"
        opened.lines.append(f"🌟 A Golden Quest door, but {why}: **+{ADVENT_GOLDEN_FALLBACK:,}** coins instead")
        return
    pick = random.Random(f"{user_id}:{day}:advent").choice(quests.POOL["golden"])
    add_quest_day(user_id, day, {"golden": pick.id})
    opened.lines.append(f"🌟 **A Golden Quest for today:** {pick.title}. It's on your `/quests` board")


def open_today(user_id, now: datetime | None = None) -> Opened | str:
    """Open today's door. Returns what it gave, or why it can't be opened: closed or opened."""
    if phase(now) != "doors":
        return "closed"
    today = _today(now)
    if not open_advent_door(user_id, today.isoformat()):
        return "opened"
    door = DOORS[today.day]
    opened = Opened(door)
    if door.kind == "coins":
        opened.coins = door.coins
        opened.lines.append(f"🎁 **Door {today.day}:** **+{door.coins:,}** coins")
    elif door.kind == "golden":
        _golden(user_id, today.isoformat(), opened)
    elif door.kind in ("material", "effect"):
        grant_cosmetic(user_id, door.item, "advent")
        what = "card" if door.kind == "material" else "card effect"
        opened.lines.append(f"🎁 **Door {today.day}:** the **{door.label}** {what} for your `/profile`. "
                            "The shop never sells it: put it on in `/shop`")
    elif door.kind == "badge":
        opened.badges.append(door.item)
        opened.lines.append(f"🎁 **Door {today.day}:** the 🎁 **{door.label}**")
    if opened.coins:
        credit(user_id, opened.coins)
        record_coin_event(user_id, "advent", opened.coins, f"Door {today.day}")
    return opened


def claim_new_year(user_id, now: datetime | None = None) -> Opened | str:
    """The New Year's door. Returns what it gave, or why not: not_yet, short, claimed or over."""
    current = phase(now)
    if current in ("before", "doors"):
        return "not_yet"
    if current == "over":
        return "over"
    if opened_count(user_id) < ADVENT_NEED:
        return "short"
    if not claim_advent_final(user_id):
        return "claimed"
    credit(user_id, ADVENT_FINAL_COINS)
    record_coin_event(user_id, "advent", ADVENT_FINAL_COINS, "New Year's door")
    opened = Opened(Door("final"), ADVENT_FINAL_COINS, badges=["winter_2027"])
    opened.lines.append(f"🎆 **Happy New Year!** The New Year's door: **+{ADVENT_FINAL_COINS:,}** coins")
    return opened


def can_open(user_id, now: datetime | None = None) -> bool:
    """Something is waiting behind a door right now: today's, or the New Year's."""
    current = phase(now)
    if current == "doors":
        return _today(now).isoformat() not in get_advent_doors(user_id)
    if current == "new_year":
        return opened_count(user_id) >= ADVENT_NEED and not has_advent_final(user_id)
    return False
