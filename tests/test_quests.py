import asyncio
from datetime import datetime, timezone

import discord
import pytest

from conftest import make_interaction
from bot import progression, quests
from bot.commands import quests as quest_command
from bot.config import INSURANCE_MAX, INSURED_GAMES, QUEST_BONUS, QUEST_REWARDS
from bot.quest_card import BoardData, QuestView, StarterData, render_board, render_starter
from bot.games.slots import merge_progress

pytestmark = pytest.mark.quests

NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
DAY = "2026-12-11"
G = quests.GameEvent


def regular_player(db, user_id=1):
    """A player past the starter quests."""
    db.create_quest_player(user_id, starter_done=True)


def give(db, quests_by_slot, user_id=1, day=DAY):
    regular_player(db, user_id)
    db.add_quest_day(user_id, day, quests_by_slot)


# ---------- the starter quests ----------

def test_a_new_player_gets_the_starter_quests_first(db):
    result = quests.apply(1, G("slots", 1, 0), now=NOW)  # any bet counts for these
    assert result.coins == 25
    assert result.lines == ["🎓 **Getting started 1/5:** Spin the slots · **+25** coins"]
    assert db.get_balance(1) == 100 + 25
    assert quests.day_quests(1, DAY) == {}, "no daily quests before the starter quests are done"
    assert [done for _, done, _ in quests.starter_progress(1)] == [True, False, False, False, False]


def test_the_starter_quests_finish_with_a_badge_and_open_the_daily_ones(db):
    for event in (G("slots", 1, 0), G("blackjack", 1, 0), G("roulette", 1, 0), G("crypto", 1, 0)):
        quests.apply(1, event, now=NOW)
    result = quests.apply(1, quests.TRADE, now=NOW)
    assert result.badges == ["fresh_start"]
    assert result.lines[-1].startswith("🎓 **Starter quests done!**")
    assert quests.starter_progress(1) is None
    assert set(quests.day_quests(1, DAY)) >= {"easy", "medium", "hard"}
    again = quests.apply(1, quests.TRADE, now=NOW)
    assert not any(line.startswith("🎓") for line in again.lines), "the chain pays once"


def test_players_with_games_before_quests_skip_the_starter_quests(db):
    for _ in range(quests.STARTER_MAX_GAMES):
        db.record_game_result(1, "slots", False, -10, 10, DAY, bet=10)
    assert quests.starter_progress(1) is None
    assert len(quests.day_quests(1, DAY)) >= 3


# ---------- the daily quests ----------

def test_a_day_has_one_quest_of_each_tier_the_same_every_time(db):
    regular_player(db)
    first = quests.day_quests(1, DAY)
    assert [state.quest.tier for state in first.values()][:3] == ["easy", "medium", "hard"]
    again = quests.day_quests(1, DAY)
    assert {slot: s.quest.id for slot, s in first.items()} == {slot: s.quest.id for slot, s in again.items()}


def test_yesterdays_quests_are_not_given_again(db):
    regular_player(db)
    for day in range(2, 28):
        before = quests.day_quests(1, f"2026-12-{day - 1:02d}")
        today = quests.day_quests(1, f"2026-12-{day:02d}")
        for tier in quests.TIERS:
            assert today[tier].quest.id != before[tier].quest.id


def test_golden_quest_falls_with_its_chance(db, monkeypatch):
    monkeypatch.setattr(quests, "GOLDEN_QUEST_CHANCE", 1.0)
    regular_player(db)
    assert quests.day_quests(1, DAY)["golden"].quest.tier == "golden"
    monkeypatch.setattr(quests, "GOLDEN_QUEST_CHANCE", 0.0)
    assert "golden" not in quests.day_quests(1, "2026-12-12")


def test_about_one_player_day_in_a_hundred_has_a_golden_quest(db):
    for user_id in range(1, 401):
        regular_player(db, user_id)
    golden = sum("golden" in quests.day_quests(user_id, DAY) for user_id in range(1, 401))
    assert 0 < golden < 16


@pytest.mark.parametrize("quest_id, events, progress", [
    ("play_5", [G("slots", 10, 0), G("coinflip", 10, 20)], 2),
    ("slots_10", [G("slots", 10, 0), G("coinflip", 10, 20)], 1),
    ("win_3", [G("slots", 10, 0), G("coinflip", 10, 20), G("roulette", 10, 10)], 1),  # a push isn't a win
    ("bet_1000", [G("slots", 300, 0), G("roulette", 250, 500)], 550),
    ("variety_3", [G("slots", 10, 0), G("slots", 10, 0), G("blackjack", 10, 0)], 2),
    ("lines_2", [G("slots", 10, 30, combos=("🍋🍋🍋",)), G("slots", 10, 60, combos=("🍋🍋🍋", "🍒🍒🍒"))], 1),
    ("natural", [G("blackjack", 10, 25, natural=True)], 1),
    ("big_line", [G("slots", 10, 30, combos=("🍉🍉🍉",)), G("slots", 10, 100, combos=("🔔🔔🔔",))], 1),
    ("bullseye", [G("roulette", 10, 360, bullseye=True)], 1),
    ("double_win", [G("blackjack", 20, 40), G("blackjack", 20, 40, doubled=True)], 1),
    ("crypto_win_2", [G("crypto", 10, 19), G("slots", 10, 20)], 1),
])
def test_how_each_kind_of_quest_counts(db, quest_id, events, progress):
    tier = quests.QUESTS[quest_id].tier
    give(db, {tier: quest_id})
    for event in events:
        quests.apply(1, event, now=NOW)
    assert quests.day_quests(1, DAY)[tier].progress == progress


def test_a_streak_starts_over_after_a_loss_and_a_push_changes_nothing(db):
    give(db, {"hard": "streak_3"})
    for event in (G("slots", 10, 20), G("slots", 10, 20), G("slots", 10, 10), G("slots", 10, 0), G("coinflip", 10, 20)):
        quests.apply(1, event, now=NOW)
    assert quests.day_quests(1, DAY)["hard"].progress == 1


def test_a_crypto_streak_only_counts_crypto(db, monkeypatch):
    give(db, {"golden": "g_crypto_3"})
    for event in (G("crypto", 10, 19), G("slots", 10, 0), G("crypto", 10, 19)):
        quests.apply(1, event, now=NOW)
    assert quests.day_quests(1, DAY)["golden"].progress == 2


def test_small_bets_dont_count_but_work_and_buying_do(db):
    give(db, {"easy": "play_5", "medium": "win_3"})
    quests.apply(1, G("slots", 9, 100), now=NOW)
    states = quests.day_quests(1, DAY)
    assert (states["easy"].progress, states["medium"].progress) == (0, 0)
    give(db, {"easy": "work_2"}, user_id=2)
    quests.apply(2, quests.WORK, now=NOW)
    assert quests.day_quests(2, DAY)["easy"].progress == 1


def test_a_finished_quest_pays_once(db):
    give(db, {"easy": "roulette_3"})
    for _ in range(2):
        assert quests.apply(1, G("roulette", 10, 0), now=NOW).coins == 0
    result = quests.apply(1, G("roulette", 10, 0), now=NOW)
    assert result.coins == QUEST_REWARDS["easy"]
    assert result.lines == [f"✅ **Quest done:** Spin the roulette 3 times · **+{QUEST_REWARDS['easy']}** coins"]
    assert quests.apply(1, G("roulette", 10, 0), now=NOW).coins == 0
    assert quests.day_quests(1, DAY)["easy"].progress == 3


def test_all_three_pay_the_bonus_once(db):
    give(db, {"easy": "play_5", "medium": "win_3", "hard": "bet_5000"})
    db.set_balance(1, 0)
    for _ in range(4):
        quests.apply(1, G("slots", 10, 20), now=NOW)
    quests.apply(1, G("slots", 5000, 0), now=NOW)  # play 5 and bet 5,000; win 3 was done on the third
    assert all(state.done for state in quests.day_quests(1, DAY).values())
    assert db.get_balance(1) == sum(QUEST_REWARDS[t] for t in quests.TIERS) + QUEST_BONUS
    assert quests.bonus_claimed(1, DAY)
    assert quests.apply(1, G("slots", 10, 20), now=NOW).coins == 0


def test_a_golden_quest_pays_a_badge_and_is_logged(db):
    give(db, {"easy": "play_5", "golden": "g_zero"})
    result = quests.apply(1, G("roulette", 10, 360, bullseye=True, zero_win=True), now=NOW)
    assert result.golden == "Win a bet on zero in roulette"
    assert "golden_ticket" in result.badges
    assert result.coins == QUEST_REWARDS["golden"]
    assert db.get_bot_stats()["events"][0][3:] == ("quest", QUEST_REWARDS["golden"], "Golden Quest")


def test_quests_of_another_day_are_left_alone(db):
    give(db, {"easy": "play_5"}, day="2026-12-10")
    quests.apply(1, G("slots", 10, 0), now=NOW)
    assert db.get_quest_day(1, "2026-12-10")["easy"][1] == 0


# ---------- replacing a quest ----------

def test_one_quest_can_be_replaced_a_day(db):
    give(db, {"easy": "play_5", "medium": "win_3", "hard": "natural"})
    assert quests.replace(1, "easy", now=NOW) == "ok"
    assert quests.day_quests(1, DAY)["easy"].quest.id != "play_5"
    assert quests.replace(1, "medium", now=NOW) == "used"
    assert quests.replace(1, "medium", now=datetime(2026, 12, 12, tzinfo=timezone.utc)) == "ok"


def test_done_and_golden_quests_cant_be_replaced(db):
    give(db, {"easy": "invest", "golden": "g_zero"})
    quests.apply(1, quests.TRADE, now=NOW)
    assert quests.replace(1, "easy", now=NOW) == "done"
    assert quests.replace(1, "golden", now=NOW) == "golden"
    assert not quests.replaced_today(1, DAY)


def test_a_replaced_quest_starts_from_zero(db):
    give(db, {"easy": "play_5"})
    quests.apply(1, G("slots", 10, 0), now=NOW)
    quests.replace(1, "easy", now=NOW)
    assert quests.day_quests(1, DAY)["easy"].progress == 0


# ---------- insurance of new players ----------

def test_a_new_players_first_games_give_back_half_a_loss(db):
    db.record_game_result(1, "slots", False, -30, 10, DAY, bet=30)
    assert quests.insurance(1, "slots", 30, 0) == (15, INSURED_GAMES - 1)
    assert db.get_balance(1) == 100 + 15
    db.record_game_result(1, "slots", False, -1000, 10, DAY, bet=1000)
    assert quests.insurance(1, "slots", 1000, 0)[0] == INSURANCE_MAX
    assert quests.insurance(1, "slots", 30, 60) == (0, 0), "nothing on a win"
    assert quests.insurance(1, "duel", 30, 0) == (0, 0), "a duel's coins went to the other player"


def test_insurance_ends_after_the_first_games(db):
    for _ in range(INSURED_GAMES + 1):
        db.record_game_result(1, "slots", False, -10, 10, DAY, bet=10)
    assert quests.insurance(1, "slots", 10, 0) == (0, 0)


def test_record_game_tells_about_quests_and_insurance(db):
    progress = progression.record_game(1, "slots", 30, 0)
    text = progress.notice()
    assert "🎓 **Getting started 1/5:** Spin the slots · **+25** coins" in text
    assert "🛟 **Beginner's insurance:** 15 coins back (9 insured games left)" in text
    assert db.get_balance(1) == 100 + 25 + 15


@pytest.mark.rewards
def test_the_starter_badge_pays_through_record_game(db, monkeypatch):
    for event in (G("slots", 1, 0), G("blackjack", 1, 0), G("roulette", 1, 0), G("crypto", 1, 0)):
        quests.apply(1, event, now=NOW)
    progress = progression.record_quest_event(1, quests.TRADE)
    assert [badge.id for badge in progress.new_badges] == ["fresh_start"]
    assert progress.coins == 100
    assert progression.record_quest_event(1, quests.TRADE).new_badges == [], "the badge pays once"


@pytest.mark.rewards
def test_players_who_skip_the_starter_quests_get_their_badge_once(db):
    for _ in range(quests.STARTER_MAX_GAMES):
        db.record_game_result(1, "slots", False, -10, 10, DAY, bet=10)
    assert quests.starter_progress(1) is None  # opening /quests first doesn't lose the badge
    progress = progression.record_quest_event(1, quests.WORK)
    assert [badge.id for badge in progress.new_badges] == ["fresh_start"]
    assert progress.coins == 100
    assert progression.record_quest_event(1, quests.WORK).new_badges == []


def test_autoplay_keeps_every_quest_line(db):
    first, second = progression.Progress(quest_lines=["a"]), progression.Progress(quest_lines=["b"], golden="g")
    merged = merge_progress([first, None, second])
    assert merged.quest_lines == ["a", "b"] and merged.golden == "g"


def test_a_golden_quest_is_told_to_the_channel(db):
    progress = progression.Progress(quest_lines=["🌟 done"], golden="Win a bet on zero in roulette")
    interaction = make_interaction(1)
    asyncio.run(progression.send_notice(interaction, progress))
    public = interaction.followup.send.call_args_list[-1]
    assert "completed a **Golden Quest**: Win a bet on zero in roulette" in public.args[0]
    assert "ephemeral" not in public.kwargs


# ---------- /quests ----------

def run_command(user_id=1):
    async def go():
        interaction = make_interaction(user_id, done=False)
        await quest_command.send_board(interaction)
        return interaction.followup.send.call_args
    return asyncio.run(go())


def test_quests_command_shows_the_starter_checklist_to_a_new_player(db):
    call = run_command()
    assert call.kwargs["file"].filename == "quests.png"
    assert "view" not in call.kwargs


def test_quests_command_shows_the_board_with_replace_buttons(db):
    regular_player(db)
    call = run_command()
    assert call.kwargs["file"].filename == "quests.png"
    labels = [item.label for item in call.kwargs["view"].children]
    assert labels == ["Replace easy", "Replace medium", "Replace hard"]


def test_board_text_when_the_picture_fails(db, monkeypatch):
    regular_player(db)
    monkeypatch.setattr(quest_command, "render_board", lambda data: 1 / 0)
    call = run_command()
    assert call.args[0].startswith("📋 **Daily quests**")


def show_after(command_name: str, user_id=1):
    async def go():
        interaction = make_interaction(user_id)
        interaction.command.name = command_name
        await quest_command.maybe_show_quests(interaction)
        return interaction.followup.send
    return asyncio.run(go())


def no_calendar(monkeypatch):
    """Outside Dec 14 to Jan 7: no advent door line under the quests (bot/commands/quests.advent_line)."""
    monkeypatch.setattr(quest_command.advent, "can_open", lambda user_id: False)


def test_the_days_quests_come_after_the_first_command_of_a_day(db, monkeypatch):
    no_calendar(monkeypatch)
    regular_player(db)
    send = show_after("slots")
    assert send.call_args.args[0].startswith("📋 **Daily quests**")
    assert send.call_args.kwargs["ephemeral"] is True
    assert [item.label for item in send.call_args.kwargs["view"].children] == ["Open the board"]
    assert not show_after("slots").called, "once a day"


def test_a_new_player_is_shown_the_starter_quests(db):
    send = show_after("help")
    assert send.call_args.args[0].startswith("🎓 **Getting started**")


def test_no_quests_notice_after_quests_itself_or_when_all_are_done(db, monkeypatch):
    no_calendar(monkeypatch)
    assert not show_after("quests").called
    give(db, {"easy": "play_5", "medium": "win_3", "hard": "natural"}, user_id=2, day=quests.today())
    for slot in ("easy", "medium", "hard"):
        db.update_quest(2, quests.today(), slot, 9, True, "")
    assert not show_after("slots", user_id=2).called


def test_reset_and_day_texts():
    assert quest_command.reset_text(datetime(2026, 12, 11, 16, 47, 30, tzinfo=timezone.utc)) == "7h 13m"
    assert quest_command.reset_text(datetime(2026, 12, 11, 23, 59, 10, tzinfo=timezone.utc)) == "1m"
    assert quest_command.day_text(NOW) == "Fri, Dec 11"


def test_the_pictures_draw():
    regular = [QuestView("easy", "Spin the slots 10 times", 4, 10, 50, False),
               QuestView("medium", "Bet 1,000 coins in total", 1200, 1000, 100, True),
               QuestView("hard", "Win 3 games in a row", 1, 3, 200, False, streak=True)]
    golden = QuestView("golden", "Guess crypto right 3 times in a row", 0, 3, 3000, False, streak=True)
    for data in (BoardData("Fri, Dec 11", "7h", regular), BoardData("Fri, Dec 11", "7h", regular + [golden]),
                 BoardData("Wed, Dec 16", "7h", regular + [golden], winter=True)):
        assert render_board(data).startswith(b"\x89PNG")
    starter = StarterData([("Spin the slots", "/slots", True, 25), ("Spin the roulette", "/roulette", False, 25)], 100)
    assert render_starter(starter).startswith(b"\x89PNG")


def test_every_quest_has_a_known_kind_and_fits_the_card():
    for quest in quests.QUESTS.values():
        assert quest.kind in ("count", "sum", "distinct", "streak", quests.WORK, quests.TRADE)
        assert len(quest.title) <= 40
