import asyncio
from datetime import datetime, timezone

import pytest

import main
from bot import season
from bot.config import SEASON_PRIZES, SEASON_TOP10_PRIZE, STARTING_BALANCE, badge_coins

from conftest import make_interaction

DEC14 = datetime(2026, 12, 14, 4, 0, tzinfo=timezone.utc)
DEC20 = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
JAN7 = datetime(2027, 1, 7, 23, 0, tzinfo=timezone.utc)
JAN8 = datetime(2027, 1, 8, 0, 1, tzinfo=timezone.utc)


def gains(db) -> dict[int, int]:
    return {user_id: gained for user_id, gained, *_ in db.get_season_board({})}


def started(db, balances: dict[int, int]):
    for user_id, balance in balances.items():
        db.set_balance(user_id, balance)
    assert season.tick(DEC14, prices={}) == "started"


def test_the_season_starts_once_and_only_on_time(db):
    db.set_balance(1, 5000)
    assert season.tick(datetime(2026, 12, 13, 23, 59, tzinfo=timezone.utc), prices={}) is None
    assert season.tick(DEC14, prices={}) == "started"
    assert season.tick(DEC20, prices={}) is None, "a restart doesn't start it again"
    assert gains(db) == {1: 0}


def test_everyone_starts_from_zero(db):
    started(db, {1: 400_000, 2: 100})
    db.credit(2, 900)
    db.set_balance(1, 399_000)
    assert gains(db) == {2: 900, 1: -1000}
    db.credit(3, 50)  # came after the start: counts from the coins every new player gets
    assert gains(db)[3] == 50


def test_pay_never_counts_as_gained(db):
    started(db, {1: 10_000, 2: 100})
    assert db.transfer(1, 2, 5000)
    assert db.transfer(2, 4, 1000)  # 4 has no account yet
    assert gains(db) == {1: 0, 2: 0, 4: 0}


def test_shop_spending_never_lowers_the_season(db):
    started(db, {1: 10_000})
    db.credit(1, 500)
    assert db.buy_cosmetic(1, "gold_24k", 3000)
    assert not db.buy_cosmetic(1, "gold_24k", 3000), "a refunded second buy doesn't move it either"
    assert db.get_balance(1) == 7500 and gains(db) == {1: 500}
    db.credit(5, 4000)  # no row at the start: counts from STARTING_BALANCE
    assert db.buy_cosmetic(5, "carbon", 4000)
    assert gains(db)[5] == 4000


def test_pay_before_the_season_changes_nothing(db):
    db.set_balance(1, 1000)
    assert db.transfer(1, 2, 500)
    assert db.season_state() == {}
    started(db, {})
    assert gains(db) == {1: 0, 2: 0}


@pytest.mark.rewards
def test_the_prizes_are_paid_once_when_it_ends(db):
    started(db, {user_id: 1000 for user_id in range(1, 13)})
    for user_id in range(1, 12):
        db.credit(user_id, 100 * user_id)  # 11 gained most, then 10, 9 ...; 12 gained nothing
    assert season.tick(JAN7, prices={}) is None, "Jan 7 is still in the season"
    assert season.tick(JAN8, prices={}) == "ended"
    assert season.tick(JAN8, prices={}) is None
    assert db.get_balance(11) == 1000 + 1100 + SEASON_PRIZES[1] + badge_coins("winter_champion")
    assert db.get_balance(9) == 1000 + 900 + SEASON_PRIZES[3] + badge_coins("winter_podium")
    assert db.get_balance(2) == 1000 + 200 + SEASON_TOP10_PRIZE, "10th place"
    assert db.get_balance(1) == 1000 + 100, "11th place"
    assert {"winter_champion"} <= db.get_badges(11) and "winter_runner_up" in db.get_badges(10)
    assert not db.get_badges(8) & {"winter_champion", "winter_runner_up", "winter_podium"}


def test_nobody_who_gained_nothing_wins(db):
    started(db, {1: 1000, 2: 1000})
    db.credit(1, 10)
    season.tick(JAN8, prices={})
    assert db.get_balance(2) == 1000


def test_winners_are_told_once(db):
    started(db, {1: 1000})
    db.credit(1, 10)
    season.tick(JAN8, prices={})

    async def go():
        client = main.BankRollBot()
        sends = []
        for _ in range(2):
            interaction = make_interaction(1)
            await client.maybe_tell_season_prize(interaction)
            sends.append(interaction.followup.send)
        return sends
    first, second = asyncio.run(go())
    assert "finished **#1**" in first.call_args.args[0] and "Winter Champion" in first.call_args.args[0]
    assert second.await_count == 0


def test_days_left():
    assert season.ends_text(DEC14) == "25 days left"
    assert season.ends_text(JAN7) == "ends today"
    assert season.is_on(DEC14) and season.is_on(JAN7) and not season.is_on(JAN8)
