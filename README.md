# BankRoll Discord Bot

A fun entertainment Discord bot featuring casino-style games with virtual currency. Users can play slots, blackjack, coinflip and roulette while tracking their stats and competing on the leaderboard.

## Features

### Interactive Games
- **Slots** (`/slots <bet>`) - 3x3 slot machine with spins drawn as animated GIFs (`bot/slots_gif.py`), 8 paying lines, and adjustable bets (~95% return)
  - **Autoplay** — `/slots <bet> spins:<2-50> stop_loss:<coins>` or the **Auto ×10** button. Each spin plays the normal animation on its own; autoplay stops early on a 10x win, at the stop-loss, when the coins run out or when the player presses Stop
- **Blackjack** (`/blackjack <bet>`) - A drawn table (`bot/blackjack_card.py`), classic 21 with Hit/Stand/Double actions, natural blackjack pays 3:2
- **Coin Flip** (`/coinflip <guess> <bet>`) - An animated coin with a crowned king and a laurel wreath on its sides (`bot/coinflip_gif.py`), simple heads/tails game with 2x payout
- **Roulette** (`/roulette <on> <bet>`) - An animated European wheel (`bot/roulette_gif.py`). Bet on red/black, odd/even, 1-18/19-36 (2x), a dozen (3x) or a single number 0-36 (36x). Real payouts, so the only house edge is the zero (~97.3% return)

`<bet>` can be a number (`500`, `1,000`, `2.5k`), `all` or `half` of your balance (capped at the maximum bet). Discord suggests `all` / `half` with the actual amounts while typing.

### Economy System
- **Balance** (`/balance [@user]`) - Check your own or another player's coins
- **Daily Reward** (`/daily_reward`) - Claim coins every day; consecutive days build a 🔥 streak (50 → 55 → 60 → 70 → 80 → 90 → 100 coins, configurable via `DAILY_STREAK_REWARDS`). Missing a day resets the streak
- **Pay** (`/pay <@user> <amount>`) - Send coins to another player
- **Pay stats** (`/paystats [@user]`) - Who a player got coins from and sent coins to with `/pay` (top 5 each, with totals), and the balance with each other player ("who owes whom"). Every transfer counts from Nov 25, 2026; older ones only from 1,000 coins up (copied once from the owner's coin log, kept since Nov 1)
- **Duel** (`/duel <@user> <bet>`) - Challenge a player to a coin flip; the winner takes both bets. Bets of duels left unanswered by a restart are refunded at startup
- **Crypto** (`/crypto bet <coin> <up|down> <bet> <minutes>`, `/crypto market`) - Bet on whether a real coin's price (BTC, ETH, SOL, BNB, XRP, DOGE, LINK, AVAX, SUI, HBAR) is higher or lower after 1, 5 or 10 minutes. `/crypto market` has a button per coin that opens a form (direction, bet and length, the last two filled in from the player's last crypto bet), and a finished bet has a "Bet again" button for its owner; both keep working after a restart (discord.py `DynamicItem`). **Portfolio** (`/crypto buy`, `/crypto sell`, `/portfolio [user]`, `bot/games/portfolio.py`): players can also hold the same coins at their real price, 1 bot coin = $1. Holding has no house edge, so every buy and sell has a 1% fee (rounded up): it keeps a rising market from printing coins and makes quick in-and-out trades pointless. Like bets, a trade's price is the first price seen after the command. The leaderboard and ranks count net worth (balance + crypto at the last price, `_worth_table` in `bot/database.py`), and `/bailout` refuses players whose crypto is worth a coin or more. Every hour the net worth of everyone holding crypto or stocks is saved (`worth_history`, kept 8 days) for the portfolio's 7-day chart. **Stocks** (`/stocks market`, `/stocks buy`, `/stocks sell`, `bot/stock_feed.py`): US stocks and ETFs as Kraken's tokenized xStocks (public API, `asset_class=tokenized_asset`, no key), in the same portfolio with the same fee, no bets. The 10 in `STOCKS` were picked by activity: most other xStocks go hours without a trade. Trades are often minutes apart, so a stock's price is the middle of the best bid and ask (polled every 10 seconds), not the last trade, which can be 0.5% off. A stock can be traded only while its market is live: the pair is online, the spread is at most 0.5% and the quotes moved in the last 10 minutes. That handles weekends, US holidays and halts without a calendar. `bot/markets.py` maps a symbol to its feed and merges both markets' prices for net worth. Cheap coins like SHIB, PEPE or ADA are left out: their price moves in steps too big for short bets, so most of them would end unchanged. A right guess pays 1.9x (5% house edge on a 50/50 market), an unchanged price returns the bet. Bets are up to 10,000 coins, at most 3 running per player. Prices come from Binance's public market data (`data-api.binance.vision`, no key) every 5 seconds (`bot/crypto_feed.py`); the last hour is kept in memory for the charts. The entry and closing prices are the first prices seen after the command and after the end, so watching a faster price elsewhere doesn't help. The card (`bot/crypto_card.py`) is redrawn every 30 seconds until the end. If no price comes, the bet is refunded; bets running during a restart are refunded at startup. Bets are limited to 10 minutes because a command's reply can only be edited for 15 minutes
- **Bailout** (`/bailout`) - 100 coins (as much as a new player starts with) for an empty wallet (and no crypto or stocks worth a coin), once per UTC day. When a game takes a player's last coins, the bot tells them privately every way back in (`/bailout`, `/daily_reward`, `/work`, `/vote`) and which ones are ready right now (`comeback_text` in `bot/progression.py`)
- **Work** (`/work`) - A quick casino job once an hour: a random task (bartender, cashier, security, slot mechanic, dealer) answered with buttons. A right answer pays 20-35 coins times the player's job rank multiplier: Trainee ×1, Dealer ×1.2 (10 shifts), Pit Boss ×1.4 (30), Casino Manager ×1.7 (75), Casino Director ×2 (120), Casino Owner ×2.3 (200), Tycoon ×2.7 (300, also the Tycoon badge). The result shows the rank's share of the pay. A wrong or late answer pays 8
- **Quests** (`/quests`) - Three quests a day (UTC): one easy (50 coins), one medium (100) and one hard (200), each picked at random from its pool in `bot/quests.py`, never yesterday's. All three pay a 150 bonus, and one quest a day can be replaced with a button. With a 1% chance a day a fourth, the Golden Quest, falls: 3,000 coins and the Golden Ticket badge, told to the whole channel when done, and never mentioned in `/help`. Only games with a bet of 10 or more count (`QUEST_MIN_BET`), so autoplay at 1 coin can't do them. The day's picks are seeded by the player and the day, so looking again never changes them. The board is a picture (`bot/quest_card.py`): cards pinned on cork, progress as punched holes; `WINTER_EVENT=1` dresses it for the New Year
  - **Starter quests** - A new player (fewer than 10 games when quests came out) first gets a checklist: spin the slots, play blackjack, spin the roulette, bet on crypto, buy a coin or a stock, any bet counts. 25–50 coins each and the Fresh Start badge (100) for all five; the daily quests open after that. Players who skip the checklist get the badge on their first game, shift or trade after quests came out
  - **Insurance** - A new player's first 10 games give back half of a loss, up to 25 coins a game (not duels: those coins went to the other player)
- **Rewards** - Every new badge pays coins once by its rarity (common 50, rare 150, epic 500, legendary 1,500; Full House 10,000), and every level-up pays the new level x 25. Rarity follows the real odds (`BADGE_RARITY` in `bot/config.py`): what a 1-coin bet reaches in a few dozen tries is rare at most. When a reward goes up, players who already had the badge get the difference once (`OLD_BADGE_COINS`); rewards that go down are never taken back
- **Big bet check** - A bet of more than half the balance (from 100 coins) asks for a confirmation first; players can turn it off with "Confirm, don't ask again"
- **Leaderboard** (`/leaderboard`) - An image card (`bot/leaderboard_card.py`) with a podium, the top 10 and your own position. Falls back to text if drawing fails
- **Help** (`/help`) - Command list, slot payouts and Terms of Service

### User Profiles
- **Profile** (`/profile [@user]`) - An image card drawn with Pillow (`bot/profile_card.py`; asset credits in `bot/assets/CREDITS.md`). Falls back to a text version if drawing fails. Avatars are downloaded only to draw the card and are never stored. It shows:
  - **Level and title** — every game gives XP (10, +5 for a win) with no daily limit. Level-up rewards pay at most 1,000 coins per UTC day (`DAILY_LEVEL_REWARD_LIMIT`), so autoplay at the minimum bet can't farm them; badge rewards aren't limited. XP used to be capped at 1,500 a day instead (Nov 7–10, 2026); the first start after that gave players back, once, the XP they missed on the days they hit the cap (XP only, no level-up coins), and they're told privately after their next command. Titles: 🪙 Rookie (1) → 🎲 Gambler (3) → 💼 High Roller (6) → 🎩 Card Shark (10) → 👑 Casino King (15) → 💎 Legend (25). The card color follows the title
  - **Badges** — 26 achievements (first win, 100 spins, 💎💎💎 line, natural 21, duel wins, a roulette number, 3-, 7- and 30-day streaks, 10,000 coins, top 3, a full grid of one symbol, the top /work rank, the starter quests, a Golden Quest, ...) plus a hint for the next one
  - **Stats** — games, win rate and best win per game, total won, favorite game and lucky symbol, playing since

- **Badges** (`/badges [@user]`) - Every badge and how to earn it

Level-ups and new badges are announced to the player privately right after the game. Rules live in `bot/progression.py`.

- **Updates** (`/updates`) - The latest changes
- **Vote** (`/vote`) - After voting for the bot on top.gg (every 12 hours), `/vote` pays 500 coins, 1,000 for a weekend vote (top.gg counts those double). The bot asks the top.gg API (v1) for the player's latest vote and pays each vote once; no webhook or public address is needed. Set `TOPGG_TOKEN` to the bot's top.gg API token; without it `/vote` only shows the voting link. With the token's Write permission the bot also posts its server count to top.gg after startup and whenever it changes (checked every 30 minutes)
- **Feedback** (`/feedback <kind> <message>`) - Send an idea, a bug report or anything else to the developer. It's saved, then DMed to the bot owner(s); one message every 5 minutes per player, up to 1,000 characters. For the DM to arrive, the owner needs a server in common with the bot and DMs from its members allowed; if a DM fails, `/admin feedback` still shows it

### Telling players what changed
Every player-facing change gets an entry in `bot/changelog.py`, in the same commit as the change. After the deploy each player gets one private "What's new" message after their next command, listing every entry they missed (only entries from the last 14 days, and only changes made after they started playing). Players don't need to be on the support server. Big updates also get a public announcement once per server (`ANNOUNCEMENT_ID` in `bot/config.py`); their changelog entry has `notify=False` so players aren't told twice. Each entry is a `major` (a new game or big system: announcement, bot status, top.gg page), `minor` (an improvement, the default) or `patch` (fixes: only listed in `/updates`, nobody is notified) update, and the bot's version shown to players in `/updates` and the "What's new" message is counted from them, oldest first: a major makes v2.2 into v3.0, a minor into v2.3, a patch into v2.2.1.

### Admin Commands
Balances are shared across every server, so admin commands are restricted to the **bot owner** (the application owner in the Developer Portal, plus anyone listed in `OWNER_IDS`). They are registered **only in the server set by `ADMIN_GUILD_ID`**, so they don't appear anywhere else or on the bot's profile. If `ADMIN_GUILD_ID` is not set, they are disabled.
- `/admin give <user> <amount>` - add coins to a player
- `/admin take <user> <amount>` - remove coins from a player
- `/admin set <user> <amount>` - set an exact balance
- `/admin player <user>` - one player's results: games, win rate and net per game (since Oct 30), the old all-time blackjack stats, and the last 7 days with bets and net (bets per day from Nov 14, the split by game from Nov 24)
- `/admin feedback` - the 10 latest messages sent with `/feedback`
- `/admin badge <user> <badge>` - give a badge the player earned but didn't get, with its coin reward (never twice)
- `/admin stats` - players, retention, daily turnover (coins bet) and the house result, the highest levels and /work ranks, popular games and the biggest coin movements. Players who played before per-game stats were added (Oct 30, 2026) count as old players, never as new ones

## Project Structure

```
bankroll_discord_bot/
├── main.py                 # Entry point
├── requirements.txt        # Dependencies
├── bot_key.env            # Bot token (create this)
├── bot_data.db            # SQLite database (auto-created)
│
├── bot/                   # Main bot package
│   ├── __init__.py
│   ├── config.py          # Configuration settings
│   ├── database.py        # Database operations
│   ├── utils.py           # Utility functions
│   ├── quests.py          # Daily, golden and starter quests, insurance of new players
│   ├── quest_card.py      # The /quests board picture
│   │
│   ├── commands/          # Command modules
│   │   ├── __init__.py
│   │   ├── economy.py     # Balance, daily, pay, leaderboard, profile
│   │   ├── admin.py       # /admin give|take|set|badge|stats (private server only)
│   │   ├── quests.py      # /quests and its replace buttons
│   │   └── general.py     # Help, /updates
│   │
│   └── games/             # Game modules
│       ├── __init__.py
│       ├── slots.py       # Slot machine game
│       ├── blackjack.py   # Blackjack game
│       ├── coinflip.py    # Coin flip game
│       ├── roulette.py    # Roulette game
│       └── duel.py        # Duels between two players
```

## Installation

### Prerequisites
- Python 3.10 or higher
- A Discord Bot Token ([Create one here](https://discord.com/developers/applications))

### Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/korolbbichey/bankroll_discord_bot.git
   cd bankroll_discord_bot
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables**

   Create a file named `bot_key.env` in the project root:
   ```env
   DISCORD_BOT_TOKEN=your_bot_token_here
   ```

4. **Run the bot**
   ```bash
   python main.py
   ```

## Installing the Bot

Bankroll supports both install types (Developer Portal → **Installation**):
- **Guild Install** (scopes `applications.commands` + `bot`) — a server admin adds the bot to a server.
- **User Install** (scope `applications.commands`) — any user adds the bot to their own profile and can use every public command on any server, in DMs and in group chats, even where the bot isn't installed. In large servers (over 25 members) where the bot isn't installed, Discord shows its replies only to the player.

The `/admin` commands are always limited to the `ADMIN_GUILD_ID` server.

## Deploying to Railway

1. Push the repo to GitHub and create a new Railway project from it. `railway.json` sets the start command (`python main.py`) and restart policy.
2. In the service **Variables**, add `DISCORD_BOT_TOKEN` (and optionally `ADMIN_GUILD_ID` / `OWNER_IDS`).
3. **Attach a Volume** to the service (e.g. mount path `/data`). The bot automatically stores `bot_data.db` in the volume via `RAILWAY_VOLUME_MOUNT_PATH`. Without a volume, all balances are wiped on every redeploy.
4. No public domain or port is needed — the bot only makes outbound connections.

To move an existing database, upload `bot_data.db` into the volume (for example with `railway ssh`) before the first start.

**Backups** (`bot/backup.py`): every day at 03:00 UTC the database is copied with SQLite's backup API (safe while the bot runs), gzipped into `backups/` next to it (the last 3 are kept) and sent to the bot's owners in DMs, so a copy also exists outside Railway. A start makes one at once if there's none from today (UTC). To restore one, use `/admin restore` with the `.db.gz` file from a DM: the bot checks it (SQLite integrity check, player accounts), shows what's in it and asks to confirm, saves the current database as a `before-restore-…` backup (so a restore can be undone the same way), copies the backup in through SQLite's backup API while running and brings it up to the current schema. If the bot can't start at all, restore by hand over `railway ssh`. No backup is kept longer than 30 days (`BACKUP_DM_DAYS`): older files on the volume are deleted, and so are the bot's own backup messages in the owners' DMs. The privacy policy promises this, so that a deleted player's data is gone from backups too.

**Privacy requests**: `/admin delete_user <player>` shows every table holding rows about a player and, after a confirmation, deletes them in one transaction. Tables are found by their player ID columns (`PLAYER_ID_COLUMNS` in `bot/database.py`), so new tables are covered without changing the command. The Terms of Service and the Privacy Policy are GitHub gists linked from `/help`. `/admin stats` shows the database, WAL, backups and disk sizes. Set `BACKUP_DM=0` on a test bot so it doesn't DM its own backups.

The volume's "usage" graph on Railway can be far above the real files (in Dec 2026 it showed 524 MB while `df` on the volume showed 1.5 MB used and the database was 224 KB): check with `railway ssh` and `ls -la $RAILWAY_VOLUME_MOUNT_PATH; df -h $RAILWAY_VOLUME_MOUNT_PATH`.

## Configuration

Environment variables:

| Variable | Required | Description |
|----------|----------|-------------|
| `DISCORD_BOT_TOKEN` | yes | Bot token |
| `OWNER_IDS` | no | Comma-separated user IDs allowed to use admin commands |
| `ADMIN_GUILD_ID` | no | ID of your private server where `/admin` commands appear (disabled if unset) |
| `DB_PATH` | no | Full path to the SQLite file (overrides the Railway volume default) |
| `BACKUP_DM` | no | `0` stops the daily backup DMs (for a test bot); backups are still made |

Edit `bot/config.py` to customize settings:

| Setting | Default | Description |
|---------|---------|-------------|
| `MAX_BET` | 100000 | Maximum bet amount |
| `MIN_BET` | 1 | Minimum bet amount |
| `DAILY_REWARD` | 50 | Daily reward amount |
| `STARTING_BALANCE` | 100 | Initial balance for new users |
| `GAME_TIMEOUT` | 60 | Game session timeout in seconds |

### Slot Machine Payouts
Every line (3 rows, 3 columns, 2 diagonals) is checked and all winning lines are paid.

| Symbol | Payout per line |
|--------|--------|
| 3x Lemon (🍋) | 1x bet |
| 3x Cherry (🍒) | 2x bet |
| 3x Watermelon (🍉) | 3x bet |
| 3x Bell (🔔) | 10x bet |
| 3x Star (⭐) | 25x bet |
| 3x Diamond (💎) | 50x bet |

## Adding New Games

To add a new game, create a file in `bot/games/` following this pattern:

```python
# bot/games/my_game.py
import discord
from discord import app_commands

def setup(client):
    """Setup my_game command."""

    @client.tree.command(name="my_game", description="Play my game!")
    async def my_game(interaction: discord.Interaction, bet: int):
        # Your game logic here
        pass
```

Then import and register it in `main.py`:
```python
from bot.games import slots, blackjack, coinflip, my_game

# In setup_hook():
my_game.setup(self)
```

## Running Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The tests use a temporary database and fake Discord interactions — they never touch `bot_data.db` and never connect to Discord. They cover the slot payouts and expected return, blackjack rules, balance atomicity, the daily reward, stats, the leaderboard, and the update announcement.

## Tech Stack

- **discord.py** - Discord API wrapper
- **SQLite** - Lightweight database for persistent storage
- **python-dotenv** - Environment variable management

## Database Schema

The bot uses SQLite with these tables:
- `currency` - User balances, daily claim tracking, and cached display names and avatar hashes (for the leaderboard; avatar pictures are never stored)
- `stats` - Slots and coinflip statistics
- `blackjack_stats` - Blackjack-specific statistics
- `symbol_counts` - Per-user slot symbol counts (for "most common symbol")
- `announcements_shown` - Which servers have already seen the current update announcement

## Contributing

Pull requests are welcome! See [CONTRIBUTING.md](CONTRIBUTING.md) for how to run the tests, what a pull request needs, and the terms for contributions.

## License

The source code is available under the [PolyForm Noncommercial License 1.0.0](LICENSE.md). In short:

- ✅ You can read and study the code, fork it, change it, send pull requests, and run your own copy for personal, hobby or other noncommercial use.
- ❌ You can't use it to make money: no selling the bot or its code, and no paid features, premium tiers, donations for coins or ads in a copy of it.
- Keep the license and its `Required Notice:` line with any copy you share.

The name **Bankroll**, its avatar and its listings (such as on top.gg) aren't part of the license: a copy must use its own name and must not present itself as this bot. Versions published before Nov 26, 2026 were under the MIT License. For anything the license doesn't allow, ask the owner.

> **Note:** This bot uses virtual currency only. No real money is involved, and users cannot lose actual funds. This is purely for entertainment purposes.
