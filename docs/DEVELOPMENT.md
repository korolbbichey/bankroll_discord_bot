# Developing Bankroll

How to run the bot, how it's deployed and how its parts work. For sending a change, see [CONTRIBUTING.md](../CONTRIBUTING.md). Most modules start with a docstring that explains their rules in more detail.

## Running it locally

Python 3.10 or newer and a bot token from the [Developer Portal](https://discord.com/developers/applications).

```bash
git clone https://github.com/korolbbichey/bankroll_discord_bot.git
cd bankroll_discord_bot
pip install -r requirements.txt
```

Put the token in `bot_key.env` in the project root (ignored by git), then start the bot:

```env
DISCORD_BOT_TOKEN=your_bot_token_here
```

```bash
python main.py
```

The database (`bot_data.db`) is created on the first start. For a second, test bot, use its own token and database, and set `BACKUP_DM=0`.

### Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

The tests use a temporary database and fake Discord interactions: they never touch `bot_data.db` and never connect to Discord. Quest rewards and new-player insurance are switched off in tests unless a test is marked `@pytest.mark.quests` (`no_quests` in `tests/conftest.py`), and badge and level rewards unless it's marked `@pytest.mark.rewards`.

## Configuration

Environment variables:

| Variable | Required | What it does |
|----------|----------|--------------|
| `DISCORD_BOT_TOKEN` | yes | The bot token |
| `ADMIN_GUILD_ID` | no | The private server where the `/admin` commands are registered (disabled if unset) |
| `OWNER_IDS` | no | Comma-separated user IDs allowed to use `/admin`, besides the application owner |
| `TOPGG_TOKEN` | no | The top.gg API token: `/vote` checks votes with it and the server count is posted. Without it `/vote` only shows the link |
| `DB_PATH` | no | Full path to the SQLite file (overrides the Railway volume) |
| `BACKUP_DM` | no | `0` stops the daily backup DMs (for a test bot); backups are still made |
| `BOT_STATUS` | no | The status under the bot's name; overrides the one in `bot/config.py`, empty hides it |
| `WINTER_EVENT` | no | `1` gives `/quests` its New Year look |

Everything else (bets, rewards, payouts, limits) is in `bot/config.py`, each setting with a comment on why it has its value.

## Install types

Both are on (Developer Portal → **Installation**):

- **Guild Install** (scopes `applications.commands` and `bot`): a server admin adds the bot to a server.
- **User Install** (scope `applications.commands`): a user adds the bot to their profile and can use every public command in any server, DM or group chat. In large servers (over 25 members) without the bot, Discord shows its replies only to the player.

The `/admin` commands are only ever registered in the `ADMIN_GUILD_ID` server.

## Deploying to Railway

1. Create a Railway project from the GitHub repo. `railway.json` sets the start command (`python main.py`) and the restart policy. Railway deploys every push to `main`.
2. In the service **Variables**, add `DISCORD_BOT_TOKEN` and the optional ones above.
3. **Attach a volume** (for example at `/data`). The database goes there automatically through `RAILWAY_VOLUME_MOUNT_PATH`. Without a volume every deploy wipes all balances.
4. No domain or port is needed: the bot only makes outbound connections.

To move an existing database, upload `bot_data.db` into the volume (for example with `railway ssh`) before the first start.

Railway's volume "usage" graph can be far above the real files (in Dec 2026 it showed 524 MB for 1.5 MB used). Check with `railway ssh` and `ls -la $RAILWAY_VOLUME_MOUNT_PATH; df -h $RAILWAY_VOLUME_MOUNT_PATH`.

### Backups

`bot/backup.py`: every day at 03:00 UTC, and at a start if there's none from today, the database is copied with SQLite's backup API (safe while the bot runs), gzipped into `backups/` next to it (the last 3 are kept) and sent to the owners in DMs. To restore, use `/admin restore` with a `.db.gz` from a DM: the bot checks it, shows what's in it, asks to confirm, saves the current database as a `before-restore-…` backup and copies the backup in while running. If the bot can't start, restore by hand over `railway ssh`.

No backup outlives 30 days (`BACKUP_DM_DAYS`): older files and the bot's own backup DMs are deleted. The privacy policy promises this, so a deleted player's data is gone from backups too.

### Privacy requests

`/admin delete_user <player>` lists every table with rows about a player and, after a confirmation, deletes them in one transaction. Tables are found by their player ID columns (`PLAYER_ID_COLUMNS` in `bot/database.py`), so new tables are covered automatically. The terms and privacy policy are in `docs/legal/` and linked from `/help`.

## Project layout

```
main.py                  entry point: setup, command sync, notices after commands
bot/
  config.py              every setting
  database.py            SQLite: tables, migrations, all reads and writes
  utils.py               bet parsing, formatting, the drawing limit
  changelog.py           what changed, for players (see below)
  progression.py         XP, levels, titles, badges and their rewards
  quests.py              daily, golden and starter quests, new-player insurance
  backup.py              daily backups and restore
  crypto_feed.py         live crypto prices (Binance)
  stock_feed.py          live stock prices (Kraken xStocks)
  markets.py             both markets behind one interface
  *_gif.py, *_card.py    the pictures, drawn with Pillow; they know nothing about Discord
  terminal.py            the trading-terminal look of the money screens
  commands/              economy, general (/help, /updates), work, quests, vote, feedback, admin
  games/                 slots, blackjack, coinflip, roulette, duel, crypto, portfolio
docs/
  legal/                 terms of service and privacy policy
  topgg/, listings/      the texts and pictures for bot list sites
tests/                   pytest, one file per area
```

## How it works

### Bets and balances

Every balance change is a single atomic `UPDATE`, so two commands at once can't spend the same coins. A bet can be a number (`500`, `1,000`, `2.5k`), `all` or `half`; Discord suggests the real amounts while typing. A bet over half the balance (from 100 coins) asks for a confirmation, which a player can turn off.

### Games

- **Slots**: all 8 lines (3 rows, 3 columns, 2 diagonals) pay and are summed, ~95.6% return (`SLOT_PAYOUTS` in config). Autoplay plays each spin's animation, stops early on a 10× win, at the stop-loss, when coins run out or on Stop; at most 3 per player.
- **Blackjack**: hit, stand, double; a natural pays 3:2.
- **Roulette**: European, one zero, real payouts, so the zero is the only edge (~97.3%).
- **Coin flip** pays 2×. **Duels** put both bets on one flip; bets of duels left unanswered by a restart are refunded at startup.
- **Crypto bets** (`bot/games/crypto.py`): up or down in 1, 5 or 10 minutes on 10 coins, 1.9× for a right guess, the bet back if the price doesn't move. The entry and closing prices are the first ones seen after the command and after the end, so a faster price elsewhere doesn't help. Bets stop at 10 minutes because a reply can only be edited for 15. Bets running during a restart are refunded. Cheap coins (SHIB, PEPE, ADA) are left out: their price moves in steps too big for short bets.

Buttons that must keep working after a restart (`/crypto market`, Bet again, the stock buttons, Buy and Sell) are discord.py `DynamicItem`s.

### Portfolio: crypto and stocks

`bot/games/portfolio.py`. Players hold real coins and stocks at their live price, 1 bot coin = $1. Holding has no house edge, so every buy and sell has a 1% fee (rounded up): it keeps a rising market from printing coins and makes quick round trips pointless. A trade takes the first price after the command.

- Crypto prices come from Binance's public data every 5 seconds (`bot/crypto_feed.py`); the last hour stays in memory for the charts.
- Stocks are Kraken's tokenized xStocks (public API, no key), polled every 10 seconds (`bot/stock_feed.py`). The 10 in `STOCKS` were picked by activity: most others go hours without a trade. The price is the middle of the best bid and ask, because the last trade can be minutes old. A stock can be traded only while its market is live (pair online, spread at most 0.5%, quotes moved in the last 10 minutes), which handles weekends, holidays and halts without a calendar.
- The leaderboard ranks by net worth (balance + holdings at the last price, `_worth_table` in `bot/database.py`). Every hour the net worth of everyone holding something is saved (`worth_history`, kept 8 days) for the 7-day chart. `/bailout` refuses players whose holdings are worth a coin or more.

### Earning coins

- **Daily reward**: 50 to 100 coins growing over a 7-day streak (`DAILY_STREAK_REWARDS`); a missed day resets it.
- **Work**: a short task with buttons once an hour. A right answer pays 20–35 times the rank's multiplier (Trainee ×1 up to Tycoon ×2.7 at 300 shifts, `WORK_RANKS`); a wrong or late one pays 8.
- **Vote**: after a vote on top.gg (every 12 hours), `/vote` pays 500, 1,000 on weekends. The bot asks the top.gg API (v1) for the player's latest vote and pays each vote once; no webhook needed. With the token's write permission it also posts the server count after startup and when it changes.
- **Bailout**: 100 coins once a UTC day for an empty wallet. When a game takes a player's last coins, the bot privately lists every way back in and which ones are ready now (`comeback_text` in `bot/progression.py`).
- **Pay**: `/pay` sends coins, `/paystats` shows who sent whom what and who owes whom (every transfer from Nov 25, 2026; before that only 1,000+, from the coin log kept since Nov 1).

### Levels, badges and rewards

`bot/progression.py`. Every finished game goes through `record_game`: 10 XP, +5 for a win, no daily limit. A level-up pays the new level × 25, at most 1,000 coins a UTC day (`DAILY_LEVEL_REWARD_LIMIT`), so autoplay at 1 coin can't farm it. Titles go from Rookie (level 1) to Legend (25), and the profile card's color follows the title.

There are 26 badges. Each pays coins once by rarity (common 50, rare 150, epic 500, legendary 1,500; overrides like Full House 10,000 in `BADGE_REWARD_OVERRIDES`). Rarity follows the real odds: what a 1-coin bet reaches in a few dozen tries is rare at most. When a reward goes up, players who already had the badge get the difference once (`OLD_BADGE_COINS`); lower rewards are never taken back. New levels and badges are told privately right after the game (`send_notice`).

### Quests

`bot/quests.py`, the picture in `bot/quest_card.py`, the command in `bot/commands/quests.py`.

- Three quests a UTC day, one per tier (easy 50, medium 100, hard 200), picked from each tier's pool and never yesterday's. All three pay a 150 bonus; one quest a day can be replaced. Picks are seeded by the player and the day, so looking again never changes them.
- With a 1% chance a day a fourth, the Golden Quest, falls: 3,000 coins and the Golden Ticket badge, announced in the channel when done. It isn't mentioned in `/help` on purpose.
- Only games with a bet of 10 or more count (`QUEST_MIN_BET`), so autoplay at 1 coin can't do them; shifts and trades always count.
- The day's quests are also shown privately after a player's first command of a UTC day (`maybe_show_quests`), because most players only ever use the games.
- **Starter quests**: a new player first gets a five-step tour (slots, blackjack, roulette, a crypto bet, a buy), any bet counts, 25–50 coins each and the Fresh Start badge at the end. Players with 10+ games when quests came out skip it and get the badge on their first event.
- **Insurance**: a new player's first 10 games give back half of a loss, up to 25 coins (not duels: those coins went to the other player).
- Every reward is guarded against paying twice by a compare-and-set in the database (`update_quest`, `claim_quest_bonus`, `set_starter`).

### Telling players what changed

Every player-facing change gets an entry at the top of `bot/changelog.py` in the same commit. After the deploy each player gets one private "What's new" message after their next command, listing the entries they missed (from the last 14 days, and only changes made after they started playing). Kinds:

- `major`: a new game or a big system. Also a public announcement once per server (`ANNOUNCEMENT_ID` in config, the embed in `bot/commands/general.py`), a new bot status and an update of the top.gg page; its entry has `notify=False` so players aren't told twice.
- `minor`: an improvement. Players get the private notice.
- `patch`: fixes. Only listed in `/updates`.

The version shown in `/updates` is counted from the kinds, oldest first: a major makes v2.2 into v3.0, a minor into v2.3, a patch into v2.2.1.

### Admin commands

Balances are shared across every server, so `/admin` is limited to the bot owners and registered only in `ADMIN_GUILD_ID`:

- `give`, `take`, `set`: change a balance
- `player`: one player's games, win rate and net per game, and their last 7 days
- `stats`: players, retention, daily games and bets, the house result, top levels and ranks, games week over week, markets, the biggest coin movements and storage sizes. Players from before per-game stats (Oct 30, 2026) count as old players, never as new ones
- `badge`: give a badge a player earned but didn't get, with its reward (never twice)
- `feedback`: the latest `/feedback` messages (each is also DMed to the owners)
- `restore`, `delete_user`: see Backups and Privacy requests

## Adding a game

Create a module in `bot/games/` with a `setup(client)` that registers its command, and call it from `setup_hook` in `main.py`. A game should parse its bet with `Bet` (`bot/utils.py`), take and pay coins with the atomic helpers in `bot/database.py`, report the result with `record_game` (`bot/progression.py`) so XP, badges and quests count it, and send the returned notice with `send_notice`. Add tests in `tests/` and a changelog entry: a new game is a `major` update.
