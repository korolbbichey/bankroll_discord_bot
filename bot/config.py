"""
Configuration settings for the BankRoll Discord Bot.
"""

import os

# Database
# DB_PATH wins; otherwise use a Railway volume if one is attached; otherwise the project folder.
_volume = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
DB_FILE = os.getenv("DB_PATH") or (os.path.join(_volume, "bot_data.db") if _volume else "bot_data.db")
# Daily backup (bot/backup.py): gzipped copies in backups/ next to the database, and the file in the owners' DMs.
BACKUP_HOUR_UTC = 3
BACKUP_KEEP = 3                                  # copies on the volume; the DMs are the long-term archive
BACKUP_DM = os.getenv("BACKUP_DM", "1") != "0"   # BACKUP_DM=0 for a test bot
BACKUP_DM_DAYS = 30   # older backup DMs are deleted: the privacy policy promises no backup outlives this

# Extra bot owners allowed to use admin commands (comma-separated Discord user IDs).
# The application owner from the Developer Portal is always allowed.
OWNER_IDS = {int(x) for x in os.getenv("OWNER_IDS", "").replace(" ", "").split(",") if x}

# Private server where the /admin commands are registered. They are not registered
# anywhere else, so they don't show up in other servers or on the bot's profile.
ADMIN_GUILD_ID = int(os.getenv("ADMIN_GUILD_ID") or 0) or None

# Custom status shown under the bot's name. Set BOT_STATUS to change it, or to an empty value to hide it.
BOT_STATUS = os.getenv("BOT_STATUS", "❄️ Winter edition: open today's door with /advent")

# One-time update notice, posted publicly once per server after the first command used there.
# The embed itself is built in bot/commands/general.py (build_announcement_embed).
# Change ANNOUNCEMENT_ID to show a new announcement to everyone again; set it to "" to disable.
ANNOUNCEMENT_ID = "2026-12-winter-edition"

# Economy settings
MAX_BET = 100000
MIN_BET = 1
DAILY_REWARD = 50
# Daily reward by streak day (claiming on consecutive UTC days). Day 1 = DAILY_REWARD,
# after the last entry the reward stays at the maximum. Missing a day resets the streak.
DAILY_STREAK_REWARDS = [DAILY_REWARD, 55, 60, 70, 80, 90, 100]
STARTING_BALANCE = 100
# Help for players who ran out of coins: once per UTC day, only with an empty balance.
# As much as a new player starts with: at 25, players who had lost everything were gone after one or two bets
# (Dec 2026, 10 of the 14 new players who came back were at 0).
BAILOUT_AMOUNT = 100
# Bet used by the quick-play buttons under the daily reward.
QUICK_PLAY_BET = 10
# Wins and transfers of at least this size are logged, so /admin stats can show where big balances came from.
COIN_EVENT_MIN = 1000
DUEL_TIMEOUT = 120  # seconds to accept a duel
MAX_TRANSFER = 1_000_000

# Progression: XP per finished game (any game) and bonus XP for a win.
XP_PER_GAME = 10
XP_PER_WIN = 5
REVIEW_ASK_LEVEL = 10  # players reaching it are asked once, with no reward, for a top.gg review (~350 games)
# Level-up rewards pay at most this many coins a day (UTC); XP and levels keep growing after that.
# Without it, autoplay at the minimum bet earns more in level rewards than it loses.
DAILY_LEVEL_REWARD_LIMIT = 1000
# Coins for reaching a level: the new level times this.
LEVEL_UP_REWARD = 25

# How hard each badge is to get: sets the color of its medal and the coins it gives once.
# Set by the real odds, not the bet: anything a 1-coin bet can reach in a few dozen tries is rare at most.
BADGE_RARITY = {
    "first_win": "common", "explorer": "common", "generous": "common", "coin_10": "common", "double_win": "common",
    "duelist": "common",
    "spins_100": "rare", "natural": "rare", "multi_line": "rare", "streak_3": "rare", "bullseye": "rare",
    "zero": "rare", "duel_5": "rare",
    "rich": "epic", "grand_tour": "epic", "jackpot": "epic", "max_bet": "epic", "week_streak": "epic",
    "diamond_line": "legendary", "podium": "legendary", "veteran": "legendary", "month_streak": "legendary",
    "full_house": "legendary", "tycoon": "legendary",
    "fresh_start": "common", "golden_ticket": "legendary",
    "advent_2026": "epic", "winter_2027": "legendary",
    "winter_champion": "legendary", "winter_runner_up": "legendary", "winter_podium": "legendary",
}
BADGE_REWARDS = {"common": 50, "rare": 150, "epic": 500, "legendary": 1500}
# Badges that pay more or less than their rarity: Full House is ~1 in 36,000 spins. Fresh Start is the reward for
# the starter quests; Golden Ticket comes on top of a Golden Quest's 3,000.
# Winter 2027 comes with the advent's 5,000 coins and the season badges with the season's prizes, so the badges
# themselves pay a little.
BADGE_REWARD_OVERRIDES = {"full_house": 10_000, "fresh_start": 100, "golden_ticket": 500, "winter_2027": 500,
                          "winter_champion": 500, "winter_runner_up": 500, "winter_podium": 500}


def badge_coins(badge_id: str) -> int:
    """The coins a badge pays once."""
    return BADGE_REWARD_OVERRIDES.get(badge_id, BADGE_REWARDS[BADGE_RARITY[badge_id]])


# Rewards before the rebalance of 2026-11-10; holders of badges that pay more now get the difference once.
OLD_BADGE_COINS = {"max_bet": 150, "week_streak": 150, "full_house": 1500}
# The day badges started paying. Badges earned before it are paid once when the bot starts (badge_backpay).
BADGE_REWARDS_SINCE = "2026-11-06"

# /work: a short task once per WORK_COOLDOWN seconds. A right answer pays the full amount, a wrong one a little.
WORK_COOLDOWN = 3600
WORK_PAY = (20, 35)
WORK_PAY_WRONG = 8
WORK_ANSWER_SECONDS = 20
# (shifts needed, job title, pay multiplier for a right answer). A multiplier, not a flat bonus, so every
# promotion is clearly felt over the random base pay: a Tycoon earns 54-94 per shift against a Trainee's 20-35.
WORK_RANKS = [(0, "Trainee", 1.0), (10, "Dealer", 1.2), (30, "Pit Boss", 1.4), (75, "Casino Manager", 1.7),
              (120, "Casino Director", 2.0), (200, "Casino Owner", 2.3), (300, "Tycoon", 2.7)]

# /crypto: bets on whether a coin's real price goes up or down. Prices come from Binance's public market data.
# Only coins whose price moves by more than the exchange's smallest step within a minute: on cheap coins like
# SHIB, PEPE or ADA most short bets ended with an unchanged price (a push), 37-66% of 1-minute bets.
CRYPTO_COINS = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "LINK", "AVAX", "SUI", "HBAR"]
CRYPTO_DURATIONS = [1, 5, 10]  # minutes; a reply can only be edited for 15 minutes after the command
CRYPTO_MAX_BET = 10_000
CRYPTO_PAYOUT = 1.9            # times the bet for a right guess: a 5% house edge on a 50/50 market
CRYPTO_MAX_OPEN = 3            # bets one player can have running at once
# /crypto buy and sell, /portfolio: holding real coins at their real price, 1 bot coin = $1.
# Holding has no house edge, so the fee is what keeps it from printing coins in a rising market, and it makes
# quick in-and-out trades pointless (a round trip costs 2%).
CRYPTO_TRADE_FEE = 0.01        # of every buy and sell, rounded up
CRYPTO_MIN_TRADE = 10          # bot coins
# /stocks: US stocks and ETFs as Kraken's tokenized xStocks (no key needed), for the portfolio only, no bets.
# Chosen by activity in late Nov 2026: these 10 had live trading in the evenings and most weekends; most other
# xStocks go hours without a trade. A stock can only be traded while its quotes are live (see stock_feed.py).
STOCKS = ["NVDA", "AAPL", "GOOGL", "TSLA", "SPY", "QQQ", "MSTR", "SPCX", "HOOD", "GLD"]

# /quests (bot/quests.py): three quests a day (easy, medium, hard), new ones at 00:00 UTC like the daily reward.
# Only games with a bet of at least QUEST_MIN_BET count: "play 5 games" at 1 coin would take autoplay ten seconds.
QUEST_REWARDS = {"easy": 50, "medium": 100, "hard": 200, "golden": 3000}
QUEST_BONUS = 150              # for all three of a day
QUEST_MIN_BET = 10
GOLDEN_QUEST_CHANCE = 1 / 30   # a day's chance of a Golden Quest, a fourth quest: about once a month of play per player
# Insurance for new players: their first games give back half of a loss, at most this much a game.
INSURED_GAMES = 10
INSURANCE_MAX = 25
# The New Year look of /quests (snow, lights, gift tags). On for the winter event.
WINTER_EVENT = os.getenv("WINTER_EVENT", "0") == "1"

# /advent (bot/advent.py): one door a day from ADVENT_FIRST to ADVENT_LAST (UTC), a missed day is gone. Players who
# opened ADVENT_NEED doors open the New Year's door from Jan 1 until ADVENT_CLAIM_UNTIL.
ADVENT_FIRST, ADVENT_LAST = "2026-12-14", "2026-12-31"
ADVENT_CLAIM_UNTIL = "2027-01-07"
ADVENT_NEED = 12
ADVENT_FINAL_COINS = 5000
ADVENT_GOLDEN_FALLBACK = 300   # a Golden Quest door when the player can't get one today (starter quests, or one fell)

# The winter season (bot/season.py): ranked by net worth gained from SEASON_FIRST to the end of SEASON_LAST (UTC).
# The top 3 get coins and a badge, places 4-10 a little.
SEASON_FIRST, SEASON_LAST = "2026-12-14", "2027-01-07"
SEASON_PRIZES = {1: 25_000, 2: 15_000, 3: 10_000}
SEASON_TOP10_PRIZE = 2_000
SEASON_BADGES = {1: "winter_champion", 2: "winter_runner_up", 3: "winter_podium"}

# /vote: coins for a vote on top.gg (once every 12 hours). Top.gg counts weekend votes double, and so do we.
VOTE_REWARD = 500

# Bets over half the balance ask for a confirmation first, unless the player turned it off.
CONFIRM_BET_SHARE = 0.5
CONFIRM_BET_MIN_BALANCE = 100

# Slot machine configuration
SLOT_SYMBOLS = ["\U0001f34b", "\U0001f352", "\U0001f349", "\U0001f514", "⭐", "\U0001f48e"]

SYMBOL_WEIGHTS = {
    "\U0001f34b": 0.3,
    "\U0001f352": 0.27,
    "\U0001f349": 0.2,
    "\U0001f514": 0.1,
    "⭐": 0.08,
    "\U0001f48e": 0.05
}

# Multiplier per winning line. All 8 lines (3 rows, 3 columns, 2 diagonals) pay and are summed.
# Expected return = 8 * sum(weight^3 * multiplier) = ~95.6% of the bet.
SLOT_PAYOUTS = {
    "\U0001f34b\U0001f34b\U0001f34b": 1,
    "\U0001f352\U0001f352\U0001f352": 2,
    "\U0001f349\U0001f349\U0001f349": 3,
    "\U0001f514\U0001f514\U0001f514": 10,
    "⭐⭐⭐": 25,
    "\U0001f48e\U0001f48e\U0001f48e": 50
}

# An animated GIF starts when the player's client has loaded it, which is later than the upload finishing.
# Result text waits this much longer (seconds) so it doesn't spoil the animation.
RESULT_DELAY_MARGIN = 1.5
# Slots are played many times in a row, so their result waits less.
SLOTS_RESULT_DELAY_MARGIN = 1.0

# Slots autoplay: spins on its own, each with the normal animation, AUTOPLAY_DELAY seconds apart after the result.
AUTOPLAY_MAX_SPINS = 50
AUTOPLAY_BUTTON_SPINS = 10      # spins started by the "Auto" button
AUTOPLAY_DELAY = 0.8           # a moment to see the result before the next spin
AUTOPLAY_STOP_MULTIPLIER = 10   # autoplay pauses on a win of this many bets, so the player sees it
AUTOPLAY_LOG_SIZE = 5           # recent spins listed under the picture
AUTOPLAY_MAX_PER_PLAYER = 3     # autoplays one player can run at the same time (each draws a GIF per spin)

# Game timeouts (in seconds)
GAME_TIMEOUT = 60
