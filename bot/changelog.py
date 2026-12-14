"""
What changed in the bot, for players.

Every player-facing change gets an entry here in the same commit. After the deploy each player is told about
new entries once, privately, after their next command (see main.py), and /updates lists the latest ones.

Each entry is one of three kinds, and the bot's version (shown to players) is counted from them, oldest first:
- major: a new game or a big system (v2.4 -> v3.0). Also gets a public announcement (ANNOUNCEMENT_ID in
  config), a new bot status and an update of the top.gg page.
- minor: an improvement of something that exists (v2.4 -> v2.5). Players get the private notice.
- patch: fixes and small tweaks (v2.4 -> v2.4.1). Only listed in /updates, nobody is notified.
"""

from dataclasses import dataclass
from datetime import date

NOTICE_DAYS = 14   # older entries are only in /updates, not sent to players coming back after a long break
NOTICE_MAX_LINES = 8
UPDATES_SHOWN = 5
KINDS = ("major", "minor", "patch")
# A teaser of the next big update, shown at the top of /updates. None when there's nothing to tease.
COMING_SOON: str | None = None


@dataclass(frozen=True)
class Entry:
    id: str            # unique and never changed: players' "seen" marks point at it
    date: str          # YYYY-MM-DD (UTC)
    title: str
    lines: tuple[str, ...]
    notify: bool = True  # False when players were already told another way (a big update's announcement)
    kind: str = "minor"  # major, minor or patch: see above


# Newest first.
CHANGELOG: list[Entry] = [
    Entry("2026-12-14-leaderboard-avatars", "2026-12-14", "Sharper avatars", (
        "🖼️ Avatars on `/leaderboard` look like themselves: once the chips have dropped, the picture turns into a "
        "sharp still in full colour",
    ), kind="patch"),
    Entry("2026-12-14-shop-season", "2026-12-14", "Shop and the season", (
        "🛍️ What you spend in `/shop` doesn't lower your winter season score",
    ), kind="patch"),
    Entry("2026-12-14-winter", "2026-12-14", "Winter edition", (
        "🎁 `/advent`: a winter calendar, Dec 14 to 31. A door a day with coins, two Golden Quests, a card material "
        "and a card effect you can't buy. A missed door stays shut",
        "🎆 Open 12 doors and the New Year's door (Jan 1 to 7) gives **5,000 coins** and the ❄️ **Winter 2027** badge",
        "🏆 Winter season until Jan 7: `/leaderboard` ranks who gains the most net worth since Dec 14. The top 3 win "
        "**25,000 / 15,000 / 10,000** coins and a badge, places 4 to 10 win 2,000. Coins sent with `/pay` don't count",
        "💳 `/profile` is a VIP card now, and `/shop` sells new looks for it: card materials, effects that move over "
        "the card and skins for the slot machine. Winter items only until Jan 7",
        "🪙 The leaderboard is a stack of chips now, and `/quests` is dressed for winter",
        "🏅 5 new badges: the calendar's, the New Year's and three for the season's top 3",
    ), notify=False, kind="major"),
    Entry("2026-12-09-golden-odds", "2026-12-09", "Golden Quests more often", (
        "🌟 A Golden Quest now shows up on **1 day in 30** instead of 1 in 100, so the 🌟 **Golden Ticket** badge "
        "is within reach. `/badges` tells how it works",
        "🔗 `/help` links the bot's source code on GitHub",
    ), kind="patch"),
    Entry("2026-12-08-trade-names", "2026-12-08", "Whose trade is it", (
        "🧾 A trade ticket now names who bought or sold: anyone can press the stock buttons under `/stocks market`",
    ), kind="patch"),
    Entry("2026-12-08-quests", "2026-12-08", "Daily quests", (
        "📋 `/quests`: three new quests every day, easy, medium and hard, for **50 to 200 coins** "
        "(games with a bet of 10 or more count)",
        "⭐ Finish all three for a **+150** bonus. Don't like one? Replace it, once a day. "
        "Your first command of the day shows them too",
        "🎓 New players start with a quick tour of the bot and the **Fresh Start** badge. "
        "Played 10+ games already? It's yours after your next game (+100 coins)",
        "🛟 A new player's first 10 games give back half of a loss, up to 25 coins",
        "🌟 …and once in a while, something rare. You'll know it when you see it",
        "🏅 2 new badges: 🎓 **Fresh Start** (100 coins) and 🌟 **Golden Ticket** (500 coins). How to get them: `/badges`",
    )),
    Entry("2026-12-02-portfolio", "2026-12-07", "Bankroll Markets", (  # the date: the planned release day
        "💼 Buy real crypto and stocks at their live price and hold them as long as you like: 1 coin here = $1",
        "📈 `/stocks market`: Nvidia, Apple, Tesla, SpaceX, the S&P 500, gold and more. Most trade even on weekends",
        "🪙 `/crypto buy` and `/stocks buy`, sell all, half or any amount. Every buy and sell has a 1% fee",
        "📊 `/portfolio` shows what it's all worth, your profit on each and your net worth over 7 days",
        "🏆 The leaderboard now counts your investments too",
        "📜 The Terms of Service and Privacy Policy now cover the portfolio (links in `/help`)",
    ), notify=False, kind="major"),
    Entry("2026-12-04-privacy", "2026-12-04", "Privacy policy", (
        "🔒 `/help` now links the Privacy Policy next to the Terms of Service",
    ), kind="patch"),
    Entry("2026-12-04-bailout", "2026-12-04", "A bigger bailout", (
        "🛟 `/bailout` now gives **100 coins** instead of 25, once a day when your wallet is empty",
        "💸 Lose your last coin and the bot shows every way back in, and which ones are ready right now",
    ), kind="patch"),
    Entry("2026-12-02-versions", "2026-12-02", "Version numbers", (
        "🔢 Updates now have version numbers: a big update is v3.0, a smaller one v2.3, a fix v2.2.1",
    ), kind="patch"),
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
    ), kind="major"),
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
    ), kind="patch"),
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
    ), notify=False, kind="major"),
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
    entries = [e for e in newer if e.notify and e.kind != "patch" and _days_between(e.date, today) <= NOTICE_DAYS]
    if not veteran:
        if first_played is None:  # hasn't played a game yet
            return []
        entries = [e for e in entries if first_played < e.date]
    return entries


def versions() -> dict[str, str]:
    """Every entry's version by id, counted from the oldest entry: 'v1.0', 'v2.3', 'v2.3.1'."""
    major = minor = patch = 0
    found = {}
    for entry in reversed(CHANGELOG):
        if entry.kind == "major":
            major, minor, patch = major + 1, 0, 0
        elif entry.kind == "minor":
            minor, patch = minor + 1, 0
        else:
            patch += 1
        found[entry.id] = f"v{major}.{minor}" + (f".{patch}" if patch else "")
    return found


def current_version() -> str:
    return versions()[CHANGELOG[0].id]


def notice_text(entries: list[Entry]) -> str:
    """One private message for every entry the player missed, headed with the newest one's version."""
    lines = [line for entry in entries for line in entry.lines]
    shown = lines[:NOTICE_MAX_LINES]
    more = len(lines) - len(shown)
    version = versions().get(entries[0].id) if entries else None
    text = f"📰 **What's new in Bankroll{f' {version}' if version else ''}**\n" + "\n".join(f"• {line}" for line in shown)
    if more:
        text += f"\n…and {more} more"
    return text + "\nAll changes: `/updates`"


def latest_id() -> str:
    return CHANGELOG[0].id
