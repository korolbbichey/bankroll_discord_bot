"""
Quests: three a day, the starter quests of a new player and the insurance of their first games.

Every day (UTC) a player gets one easy, one medium and one hard quest, each picked at random from its pool, and
with a small chance a fourth, the Golden Quest. All three regular ones done pay a bonus. One quest a day can be
replaced. A day's picks are seeded by the player and the day, so they are the same however often they are looked
at, and yesterday's quests are left out.

A new player first gets the starter quests: one of each part of the bot. The daily quests open when they're done.

Games report to on_game() through progression.record_game(); /work and buying report to on_work() and on_trade().
"""

import logging
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from .config import (GOLDEN_QUEST_CHANCE, INSURANCE_MAX, INSURED_GAMES, QUEST_BONUS, QUEST_MIN_BET, QUEST_REWARDS)
from .database import (add_quest_day, claim_quest_bonus, claim_quest_replace, count_games, create_quest_player,
                       credit, get_quest_day, get_quest_player, is_veteran, record_coin_event, replace_quest,
                       set_starter, update_quest)

logger = logging.getLogger(__name__)

TIERS = ("easy", "medium", "hard")
SLOTS = TIERS + ("golden",)


@dataclass(frozen=True)
class GameEvent:
    """A finished game, as progression.record_game() saw it."""
    game: str
    bet: int
    payout: int
    combos: tuple[str, ...] = ()   # the slot lines won, like "⭐⭐⭐"
    natural: bool = False          # blackjack on the deal
    doubled: bool = False
    bullseye: bool = False         # a roulette bet on one number won
    zero_win: bool = False         # the roulette ball landed on 0 and the bet won

    @property
    def won(self) -> bool:
        return self.payout > self.bet

    @property
    def lost(self) -> bool:
        return self.payout < self.bet


WORK, TRADE = "work", "trade"  # the events that aren't games


@dataclass(frozen=True)
class Quest:
    id: str
    tier: str
    title: str
    goal: int
    # count: games that pass the test · sum: coins bet · distinct: different games · streak: wins in a row among the
    # games that pass the test (a loss starts over, a push changes nothing) · work: /work shifts · trade: buys
    kind: str = "count"
    test: Callable[[GameEvent], bool] = lambda event: True
    command: str = ""  # where to do it, shown on the starter checklist


def _game(name):
    return lambda event: event.game == name


def _line_of(*symbols):
    return lambda event: event.game == "slots" and any(combo.startswith(symbols) for combo in event.combos)


POOL = {
    "easy": [
        Quest("play_5", "easy", "Play 5 games", 5),
        Quest("slots_10", "easy", "Spin the slots 10 times", 10, test=_game("slots")),
        Quest("blackjack_3", "easy", "Play 3 hands of blackjack", 3, test=_game("blackjack")),
        Quest("roulette_3", "easy", "Spin the roulette 3 times", 3, test=_game("roulette")),
        Quest("coinflip_5", "easy", "Flip the coin 5 times", 5, test=_game("coinflip")),
        Quest("work_2", "easy", "Work 2 shifts", 2, kind=WORK),
        Quest("invest", "easy", "Buy a coin or a stock", 1, kind=TRADE),
    ],
    "medium": [
        Quest("win_3", "medium", "Win 3 games", 3, test=lambda e: e.won),
        Quest("variety_3", "medium", "Play 3 different games", 3, kind="distinct"),
        Quest("crypto_win", "medium", "Win a bet on crypto", 1, test=lambda e: e.game == "crypto" and e.won),
        Quest("bet_1000", "medium", "Bet 1,000 coins in total", 1000, kind="sum"),
        Quest("blackjack_win_2", "medium", "Win 2 hands of blackjack", 2, test=lambda e: e.game == "blackjack" and e.won),
        Quest("lines_2", "medium", "Win on 2 lines in one spin", 1,
              test=lambda e: e.game == "slots" and len(e.combos) >= 2),
    ],
    "hard": [
        Quest("natural", "hard", "Get a blackjack", 1, test=lambda e: e.natural),
        Quest("big_line", "hard", "Hit a line of bells or better", 1, test=_line_of("🔔", "⭐", "💎")),
        Quest("bullseye", "hard", "Win a roulette bet on one number", 1, test=lambda e: e.bullseye),
        Quest("streak_3", "hard", "Win 3 games in a row", 3, kind="streak"),
        Quest("bet_5000", "hard", "Bet 5,000 coins in total", 5000, kind="sum"),
        Quest("crypto_win_2", "hard", "Win 2 bets on crypto", 2, test=lambda e: e.game == "crypto" and e.won),
        Quest("double_win", "hard", "Win a hand after doubling down", 1,
              test=lambda e: e.game == "blackjack" and e.doubled and e.won),
    ],
    # Hard, but one evening of play can do it. Never mentioned in /help: players find out when someone gets one.
    "golden": [
        Quest("g_zero", "golden", "Win a bet on zero in roulette", 1, test=lambda e: e.zero_win),
        Quest("g_streak_5", "golden", "Win 5 games in a row", 5, kind="streak"),
        Quest("g_natural_2", "golden", "Get 2 blackjacks", 2, test=lambda e: e.natural),
        Quest("g_stars", "golden", "Hit a line of stars in slots", 1, test=_line_of("⭐")),
        Quest("g_crypto_3", "golden", "Guess crypto right 3 times in a row", 3, kind="streak",
              test=_game("crypto")),
    ],
}
# One of each part of the bot, in this order on the checklist. Any bet counts: it's about finding the games.
STARTER = [
    Quest("s_slots", "starter", "Spin the slots", 1, test=_game("slots"), command="/slots"),
    Quest("s_blackjack", "starter", "Play a hand of blackjack", 1, test=_game("blackjack"), command="/blackjack"),
    Quest("s_roulette", "starter", "Spin the roulette", 1, test=_game("roulette"), command="/roulette"),
    Quest("s_crypto", "starter", "Bet on a crypto price", 1, test=_game("crypto"), command="/crypto bet"),
    Quest("s_invest", "starter", "Buy a coin or a stock", 1, kind=TRADE, command="/stocks market"),
]
STARTER_REWARDS = {"s_slots": 25, "s_blackjack": 25, "s_roulette": 25, "s_crypto": 50, "s_invest": 50}
STARTER_MAX_GAMES = 10   # players who had played this many games when quests came out skip the starter quests
QUESTS = {quest.id: quest for quests in POOL.values() for quest in quests} | {quest.id: quest for quest in STARTER}


@dataclass
class QuestState:
    slot: str
    quest: Quest
    progress: int = 0
    done: bool = False
    extra: str = ""

    @property
    def reward(self) -> int:
        return QUEST_REWARDS[self.slot]


@dataclass
class QuestResult:
    """What an event did: coins paid (already credited), lines for the notice, badges to give."""
    coins: int = 0
    lines: list[str] = field(default_factory=list)
    badges: list[str] = field(default_factory=list)
    golden: str | None = None   # the title of a Golden Quest just done, for the public message


def today(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def _yesterday(day: str) -> str:
    return (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")


def ensure_player(user_id) -> tuple[set[str], bool, str | None, str | None]:
    """The player's quest record, made on their first event: new players get the starter quests."""
    player = get_quest_player(user_id)
    if player is None:
        create_quest_player(user_id, starter_done=is_veteran(user_id) or count_games(user_id) >= STARTER_MAX_GAMES)
        player = get_quest_player(user_id)
    return player


def _pick(seed: str, tier: str, exclude: set[str]) -> Quest:
    choices = [quest for quest in POOL[tier] if quest.id not in exclude] or POOL[tier]
    return random.Random(seed).choice(choices)


def day_quests(user_id, day: str | None = None) -> dict[str, QuestState]:
    """The day's quests, given out on the first look. Empty while the starter quests aren't done."""
    day = day or today()
    _, starter_done, _, _ = ensure_player(user_id)
    if not starter_done:
        return {}
    rows = get_quest_day(user_id, day)
    if not rows:
        yesterday = {quest for quest, _, _, _ in get_quest_day(user_id, _yesterday(day)).values()}
        picks = {tier: _pick(f"{user_id}:{day}:{tier}", tier, yesterday).id for tier in TIERS}
        luck = random.Random(f"{user_id}:{day}:golden")
        if luck.random() < GOLDEN_QUEST_CHANCE:
            picks["golden"] = luck.choice(POOL["golden"]).id
        add_quest_day(user_id, day, picks)
        rows = get_quest_day(user_id, day)
    return {slot: QuestState(slot, QUESTS[quest], progress, done, extra)
            for slot, (quest, progress, done, extra) in sorted(rows.items(), key=lambda item: SLOTS.index(item[0]))
            if quest in QUESTS}


def advance(quest: Quest, progress: int, extra: str, event) -> tuple[int, str] | None:
    """The quest's progress after an event, or None if the event doesn't touch it."""
    if quest.kind in (WORK, TRADE):
        return (progress + 1, extra) if event == quest.kind else None
    if not isinstance(event, GameEvent) or not quest.test(event):
        return None
    if quest.kind == "count":
        return progress + 1, extra
    if quest.kind == "sum":
        return progress + event.bet, extra
    if quest.kind == "distinct":
        games = set(filter(None, extra.split(",")))
        if event.game in games:
            return None
        games.add(event.game)
        return len(games), ",".join(sorted(games))
    if quest.kind == "streak":
        if event.won:
            return progress + 1, extra
        return (0, extra) if event.lost and progress else None
    raise ValueError(f"unknown quest kind {quest.kind}")


def _starter(user_id, done_ids: set[str], event, result: QuestResult):
    new = [quest for quest in STARTER if quest.id not in done_ids and advance(quest, 0, "", event)]
    if not new:
        return
    done = done_ids | {quest.id for quest in new}
    finished = len(done) == len(STARTER)
    if not set_starter(user_id, done, finished):
        return
    for quest in new:
        reward = STARTER_REWARDS[quest.id]
        result.coins += reward
        result.lines.append(f"🎓 **Getting started {len(done_ids) + new.index(quest) + 1}/{len(STARTER)}:** "
                            f"{quest.title} · **+{reward:,}** coins")
    if finished:
        result.badges.append("fresh_start")
        result.lines.append("🎓 **Starter quests done!** Your daily quests are open now: `/quests`")


def apply(user_id, event, now: datetime | None = None) -> QuestResult:
    """Count an event (a GameEvent, WORK or TRADE) toward the player's quests and pay what it completed."""
    result = QuestResult()
    done_ids, starter_done, _, _ = ensure_player(user_id)
    if not starter_done:
        _starter(user_id, done_ids, event, result)
    else:
        # Players who skipped the tour (they knew the bot before quests) get its badge too, on their first event;
        # award_badges gives a badge only once, so asking again on every event costs nothing.
        result.badges.append("fresh_start")
        day = today(now)
        states = day_quests(user_id, day)
        small_bet = isinstance(event, GameEvent) and event.bet < QUEST_MIN_BET
        for state in states.values():
            if state.done or (small_bet and state.quest.kind not in (WORK, TRADE)):
                continue
            moved = advance(state.quest, state.progress, state.extra, event)
            if moved is None:
                continue
            progress, extra = moved
            done = progress >= state.quest.goal
            if not update_quest(user_id, day, state.slot, progress, done, extra) or not done:
                continue
            state.done = True
            result.coins += state.reward
            if state.slot == "golden":
                result.golden = state.quest.title
                result.badges.append("golden_ticket")
                result.lines.append(f"🌟 **Golden Quest done:** {state.quest.title} · **+{state.reward:,}** coins")
                record_coin_event(user_id, "quest", state.reward, "Golden Quest")
            else:
                result.lines.append(f"✅ **Quest done:** {state.quest.title} · **+{state.reward:,}** coins")
        regular = [state for state in states.values() if state.slot in TIERS]
        if (len(regular) == len(TIERS) and all(state.done for state in regular) and result.lines
                and claim_quest_bonus(user_id, day)):
            result.coins += QUEST_BONUS
            result.lines.append(f"⭐ **All three quests done!** Bonus **+{QUEST_BONUS:,}** coins")
    if result.coins:
        credit(user_id, result.coins)
    return result


def safe_apply(user_id, event) -> QuestResult:
    """apply() for use inside games and commands: a quest error is logged and never breaks what reported it."""
    try:
        return apply(user_id, event)
    except Exception:
        logger.exception("Failed to count %s toward quests", event)
        return QuestResult()


def replace(user_id, slot: str, now: datetime | None = None) -> str:
    """Swap a quest for another of its tier: 'ok', or why not: 'none', 'golden', 'done' or 'used'."""
    day = today(now)
    state = day_quests(user_id, day).get(slot)
    if state is None:
        return "none"
    if slot == "golden":
        return "golden"
    if state.done:
        return "done"
    if not claim_quest_replace(user_id, day):
        return "used"
    yesterday = {quest for quest, _, _, _ in get_quest_day(user_id, _yesterday(day)).values()}
    new = _pick(f"{user_id}:{day}:{slot}:replaced", slot, yesterday | {state.quest.id})
    replace_quest(user_id, day, slot, new.id)
    return "ok"


def insurance(user_id, game: str, bet: int, payout: int) -> tuple[int, int]:
    """
    A new player's first games give back half of a loss, at most INSURANCE_MAX. Call after the game is recorded.
    Returns (coins given back, insured games left). Duels aren't insured: the coins went to the other player.
    """
    if payout >= bet or game == "duel" or is_veteran(user_id):
        return 0, 0
    played = count_games(user_id)
    if played > INSURED_GAMES:
        return 0, 0
    back = min(INSURANCE_MAX, (bet - payout) // 2)
    if back:
        credit(user_id, back)
    return back, INSURED_GAMES - played


def starter_progress(user_id) -> list[tuple[Quest, bool, int]] | None:
    """The starter checklist: (quest, done, reward) in order, or None once the chain is over."""
    done_ids, starter_done, _, _ = ensure_player(user_id)
    if starter_done:
        return None
    return [(quest, quest.id in done_ids, STARTER_REWARDS[quest.id]) for quest in STARTER]


def seconds_to_reset(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((tomorrow - now).total_seconds())


def bonus_claimed(user_id, day: str | None = None) -> bool:
    player = get_quest_player(user_id)
    return bool(player and player[3] == (day or today()))


def replaced_today(user_id, day: str | None = None) -> bool:
    player = get_quest_player(user_id)
    return bool(player and player[2] == (day or today()))
