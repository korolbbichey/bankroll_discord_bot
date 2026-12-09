"""
The winter season: who gains the most net worth (balance + crypto + stocks) from SEASON_FIRST to the end of
SEASON_LAST. Everyone starts at zero, so a newcomer can beat the richest player. Coins sent with /pay don't count
(see database._season_pay). When it ends the top 3 get coins and a badge, places 4-10 a little.

A background task starts the season (remembers everyone's net worth) and ends it (pays the prizes); both are
stored, so a restart never does either twice.
"""

import asyncio
import logging
from datetime import date, datetime, timezone

from . import crypto_feed, markets, progression
from .config import SEASON_BADGES, SEASON_FIRST, SEASON_LAST, SEASON_PRIZES, SEASON_TOP10_PRIZE
from .database import end_season, get_season_board, season_state, start_season

logger = logging.getLogger(__name__)

FIRST = datetime.strptime(SEASON_FIRST, "%Y-%m-%d").date()
LAST = datetime.strptime(SEASON_LAST, "%Y-%m-%d").date()
CHECK_EVERY = 60


def _today(now: datetime | None) -> date:
    return (now or datetime.now(timezone.utc)).date()


def is_on(now: datetime | None = None) -> bool:
    return FIRST <= _today(now) <= LAST


def days_left(now: datetime | None = None) -> int:
    """Days until the season ends, counting today."""
    return (LAST - _today(now)).days + 1


def board(prices: dict[str, float] | None = None) -> list[tuple[int, int, str | None, str | None, int]]:
    """Every player as (user_id, gained, username, avatar_hash, xp), most gained first."""
    return get_season_board(markets.prices() if prices is None else prices)


def prizes(rows) -> list[tuple[int, int, int]]:
    """(user_id, rank, coins) for the top 10 of the board. Only players who gained something win anything."""
    return [(user_id, rank, SEASON_PRIZES.get(rank, SEASON_TOP10_PRIZE))
            for rank, (user_id, gained, *_) in enumerate(rows[:10], start=1) if gained > 0]


def tick(now: datetime | None = None, prices: dict[str, float] | None = None) -> str | None:
    """Start or end the season when it's time. Returns "started", "ended" or None."""
    today, state = _today(now), season_state()
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d %H:%M")
    prices = markets.prices() if prices is None else prices
    if FIRST <= today <= LAST and "started" not in state:
        return "started" if start_season(prices, stamp) else None
    if today > LAST and "started" in state and "ended" not in state:
        won = prizes(get_season_board(prices))
        if not end_season(won, stamp):
            return None
        for user_id, rank, _ in won:
            if rank in SEASON_BADGES:
                progression.record_badges(user_id, [SEASON_BADGES[rank]])  # pays the badge's coins too
        logger.info("The winter season ended: %d prizes paid", len(won))
        return "ended"
    return None


async def keep_season():
    """Background task: start and end the season on time, once the prices are fresh (net worth needs them)."""
    while True:
        try:
            if crypto_feed.feed.is_fresh():
                result = await asyncio.to_thread(tick)
                if result:
                    logger.info("Winter season %s", result)
        except Exception:
            logger.exception("Couldn't start or end the winter season")
        await asyncio.sleep(CHECK_EVERY)


def ends_text(now: datetime | None = None) -> str:
    left = days_left(now)
    return "ends today" if left == 1 else f"{left} days left"
