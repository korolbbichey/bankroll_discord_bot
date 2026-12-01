"""
What changed in the bot, for players.

Every player-facing change gets an entry here in the same commit. After the deploy each player is told about
new entries once, privately, after their next command (see main.py), and /updates lists the latest ones.
Big updates also have their own public announcement (ANNOUNCEMENT_ID in config).
"""

from dataclasses import dataclass
from datetime import date

NOTICE_DAYS = 14   # older entries are only in /updates, not sent to players coming back after a long break
NOTICE_MAX_LINES = 8
UPDATES_SHOWN = 5


@dataclass(frozen=True)
class Entry:
    id: str            # unique and never changed: players' "seen" marks point at it
    date: str          # YYYY-MM-DD (UTC)
    title: str
    lines: tuple[str, ...]
    notify: bool = True  # False when players were already told another way (a big update's announcement)


# Newest first.
CHANGELOG: list[Entry] = [
    Entry("2026-12-02-portfolio", "2026-12-02", "Your own crypto portfolio", (
        "💼 `/crypto buy` real coins at their live price and hold them as long as you like: 1 coin here = $1",
        "📊 `/portfolio` shows what your crypto is worth, your profit on each coin and your net worth over 7 days",
        "💸 `/crypto sell` all, half or any amount. Every buy and sell has a 1% fee",
        "🏆 The leaderboard now counts your crypto too",
    )),
    Entry("2026-12-01-crypto-buttons", "2026-12-01", "Faster crypto bets and HBAR", (
        "🪙 `/crypto market` has a button for every coin: press one, pick up or down and bet",
        "🆕 You can now bet on **HBAR** (Hedera) too",
        "🔁 A finished bet has a **Bet again** button for the same bet in one press",
    )),
    Entry("2026-11-28-crypto-chart", "2026-11-28", "Exchange-style crypto charts", (
        "🕯️ `/crypto bet` now shows candles with a price scale, like on an exchange",
    )),
    Entry("2026-11-27-crypto", "2026-11-27", "Bet on real crypto prices", (
        "📈 `/crypto bet`: will BTC, ETH, SOL, BNB, XRP, DOGE, LINK, AVAX or SUI go up or down in 1, 5 or 10 minutes?",
        "🎯 Guess right and win **1.9x** your bet (up to 10,000). If the price doesn't move, you get your bet back",
        "📊 A live chart follows the real price until your bet ends. `/crypto market` shows every coin",
    )),
    Entry("2026-11-25-paystats", "2026-11-25", "Who owes whom", (
        "💸 `/paystats [user]`: who sent coins to whom with `/pay`, and who owes whom",
        "📜 Transfers of 1,000+ count from Nov 1, smaller ones from today",
    )),
    Entry("2026-11-22-vote", "2026-11-22", "Vote for coins", (
        "🗳️ Bankroll is on top.gg! Vote for the bot, then use `/vote` again to get **500 coins**",
        "⏰ You can vote every 12 hours, and weekend votes pay double",
    )),
    Entry("2026-11-12-feedback", "2026-11-12", "Send feedback", (
        "📬 `/feedback`: send an idea or a bug report straight to the developer",
    )),
    Entry("2026-11-12-work", "2026-11-12", "Bigger promotions at /work", (
        "💼 3 new ranks: Casino Director (120 shifts), Casino Owner (200) and Tycoon (300)",
        "📈 Every rank now multiplies your pay: from ×1.2 as a Dealer up to ×2.7 as a Tycoon",
        "💵 The result shows how much of your pay is your rank's bonus",
        "🏅 New legendary badge **Tycoon** for reaching the top rank (1,500 coins)",
    )),
    Entry("2026-11-10-badges", "2026-11-10", "Badge rewards rebalanced", (
        "💯 **Full House** now pays **10,000** coins",
        "💸 Big Spender and 🔥 On Fire now pay 500",
        "🌱 New badge **Warming Up**: claim the daily reward 3 days in a row (150)",
        "💰 Jackpot is now for a 25x win in slots",
        "🎯 Bullseye, 🟢 Green Zero and 🥇 Champion pay 150, ⚔️ Duelist 50",
        "Had a badge that pays more now? You got the difference. Nothing was taken back. Full list: `/badges`",
    )),
    Entry("2026-11-10-levels", "2026-11-10", "Level up as much as you play", (
        "📈 No more daily XP limit: every game counts toward your level again",
        "🎁 Level-up rewards are limited to 1,000 coins a day instead. Badge rewards have no limit",
    )),
    Entry("2026-11-10-autoplay", "2026-11-10", "Smoother autoplay", (
        "🔁 Autoplay plays each spin's animation once: the numbers update together with the next spin",
        "🎰 Slots, roulette and coinflip no longer replay the animation when the result appears",
    )),
    Entry("2026-11-09-bets", "2026-11-09", "Bigger bets and a new badge", (
        "💰 Max bet is now **100,000**",
        "💯 New legendary badge **Full House**: fill the whole slot grid with one symbol",
        "💸 **Big Spender** is now for any bet of 10,000 or more",
        "📊 XP from games is limited to 1,500 a day (UTC); you can keep playing after that",
        "🔁 Up to 3 autoplays at once, and level-up messages no longer repeat",
    )),
    Entry("2026-11-06-roulette", "2026-11-06", "Roulette is here!", (
        "🎡 `/roulette`: an animated European wheel",
        "💼 `/work` once an hour, and badges and level-ups pay coins",
        "🏅 8 new badges, 🔁 slots autoplay and a 3D coin",
    ), notify=False),
]


def _days_between(earlier: str, later: str) -> int:
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


def unseen_entries(last_seen: str | None, first_played: str | None, veteran: bool, today: str) -> list[Entry]:
    """
    Entries to tell a player about: newer than the last one they were told about, recent, and from after they
    started playing (a new player doesn't need to hear what changed before they came).
    """
    ids = [entry.id for entry in CHANGELOG]
    newer = CHANGELOG[:ids.index(last_seen)] if last_seen in ids else CHANGELOG
    entries = [e for e in newer if e.notify and _days_between(e.date, today) <= NOTICE_DAYS]
    if not veteran:
        if first_played is None:  # hasn't played a game yet
            return []
        entries = [e for e in entries if first_played < e.date]
    return entries


def notice_text(entries: list[Entry]) -> str:
    """One private message for every entry the player missed."""
    lines = [line for entry in entries for line in entry.lines]
    shown = lines[:NOTICE_MAX_LINES]
    more = len(lines) - len(shown)
    text = "📰 **What's new in Bankroll**\n" + "\n".join(f"• {line}" for line in shown)
    if more:
        text += f"\n…and {more} more"
    return text + "\nAll changes: `/updates`"


def latest_id() -> str:
    return CHANGELOG[0].id
