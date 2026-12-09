import asyncio
from datetime import date, datetime, timezone

import pytest

from bot import advent, quests
from bot.advent_card import render_advent
from bot.commands import advent as advent_command
from bot.commands import quests as quest_command
from bot.config import ADVENT_FINAL_COINS, ADVENT_GOLDEN_FALLBACK, ADVENT_NEED, STARTING_BALANCE

from conftest import make_interaction


def at(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 12, 0, tzinfo=timezone.utc)


DEC = {n: at(date(2026, 12, n)) for n in range(1, 32)}
JAN = {n: at(date(2027, 1, n)) for n in range(1, 10)}


def opened_days(db, user_id, days):
    for n in days:
        db.open_advent_door(user_id, f"2026-12-{n:02d}")


def test_every_day_has_a_door_and_the_coins_add_up():
    assert [day.day for day in advent.days()] == list(range(14, 32))
    assert set(advent.DOORS) == set(range(14, 32))
    assert sum(door.coins for door in advent.DOORS.values()) == 4000


def test_phases():
    assert advent.phase(DEC[13]) == "before"
    assert advent.phase(DEC[14]) == advent.phase(DEC[31]) == "doors"
    assert advent.phase(JAN[1]) == advent.phase(JAN[7]) == "new_year"
    assert advent.phase(JAN[8]) == "over"


def test_a_door_pays_once_and_only_on_its_day(db):
    assert advent.open_today(1, DEC[13]) == "closed"
    opened = advent.open_today(1, DEC[16])
    assert opened.coins == 200 and "+200" in opened.lines[0]
    assert db.get_balance(1) == STARTING_BALANCE + 200
    assert advent.open_today(1, DEC[16]) == "opened"
    assert db.get_balance(1) == STARTING_BALANCE + 200


def test_missed_days_burn(db):
    opened_days(db, 1, [14, 16])
    states = {state.day.day: state.state for state in advent.calendar(1, DEC[17])}
    assert (states[14], states[15], states[16], states[17], states[18]) == ("opened", "missed", "opened", "today",
                                                                          "locked")


def test_a_golden_door_puts_a_golden_quest_on_todays_board(db, monkeypatch):
    monkeypatch.setattr(quests, "GOLDEN_QUEST_CHANCE", 0.0)
    monkeypatch.setattr(quests, "today", lambda now=None: "2026-12-18")
    db.create_quest_player(1, starter_done=True)
    opened = advent.open_today(1, DEC[18])
    assert opened.coins == 0 and "Golden Quest for today" in opened.lines[0]
    states = quests.day_quests(1, "2026-12-18")
    assert set(states) == {"easy", "medium", "hard", "golden"}, "the regular quests are still given"


def test_a_golden_door_gives_coins_when_there_cant_be_a_golden_quest(db, monkeypatch):
    db.create_quest_player(1, starter_done=False)  # still on the starter quests
    opened = advent.open_today(1, DEC[28])
    assert opened.coins == ADVENT_GOLDEN_FALLBACK
    monkeypatch.setattr(quests, "GOLDEN_QUEST_CHANCE", 1.0)  # one fell on its own
    db.create_quest_player(2, starter_done=True)
    assert advent.open_today(2, DEC[18]).coins == ADVENT_GOLDEN_FALLBACK


def test_a_look_door_gives_the_look_and_the_last_door_a_badge(db):
    advent.open_today(1, DEC[21])
    advent.open_today(1, DEC[24])
    assert db.get_cosmetics(1) == {"frame_snowflake", "bg_christmas_eve"}
    assert advent.open_today(1, DEC[31]).badges == ["advent_2026"]


def test_the_new_years_door(db):
    opened_days(db, 1, range(14, 14 + ADVENT_NEED))
    opened_days(db, 2, range(14, 14 + ADVENT_NEED - 1))
    assert advent.claim_new_year(1, DEC[31]) == "not_yet"
    assert advent.claim_new_year(2, JAN[1]) == "short"
    opened = advent.claim_new_year(1, JAN[1])
    assert opened.coins == ADVENT_FINAL_COINS and opened.badges == ["winter_2027"]
    assert db.get_balance(1) == STARTING_BALANCE + ADVENT_FINAL_COINS
    assert advent.claim_new_year(1, JAN[2]) == "claimed"
    assert advent.claim_new_year(3, JAN[8]) == "over"


def test_can_open(db):
    assert advent.can_open(1, DEC[14])
    advent.open_today(1, DEC[14])
    assert not advent.can_open(1, DEC[14]) and advent.can_open(1, DEC[15])
    assert not advent.can_open(1, JAN[1]), "too few doors"
    opened_days(db, 1, range(15, 15 + ADVENT_NEED))
    assert advent.can_open(1, JAN[1])
    advent.claim_new_year(1, JAN[1])
    assert not advent.can_open(1, JAN[2]) and not advent.can_open(1, DEC[13])


@pytest.mark.parametrize("now", [DEC[14], DEC[22], DEC[31], JAN[1], JAN[5]])
def test_the_calendar_draws(db, now):
    opened_days(db, 1, [14, 15, 16, 18, 19, 20, 21])
    data = advent_command.card_data(1, now)
    assert render_advent(data)[:4] == b"\x89PNG"
    assert "Winter calendar" in advent_command.fallback_text(data)


def test_the_new_years_door_text(db):
    assert advent_command.card_data(1, DEC[30]).final_in == "in 2 days"
    assert advent_command.card_data(1, DEC[31]).final_in == "tomorrow"
    assert advent_command.card_data(1, JAN[2]).final_note == f"0 of {ADVENT_NEED} doors opened"


@pytest.mark.quests
def test_the_days_notice_tells_about_a_waiting_door(db, monkeypatch):
    monkeypatch.setattr(advent, "_today", lambda now=None: date(2026, 12, 15))
    db.create_quest_player(1, starter_done=True)

    async def go(command):
        interaction = make_interaction(1)
        interaction.command.name = command
        await quest_command.maybe_show_quests(interaction)
        return interaction.followup.send
    send = asyncio.run(go("slots"))
    assert "winter calendar is waiting" in send.call_args.args[0]
    assert [item.label for item in send.call_args.kwargs["view"].children] == ["Open the board", "Open the calendar"]
