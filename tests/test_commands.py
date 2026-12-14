import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
from discord import app_commands
import pytest

import main
from bot.progression import BADGES
from bot.config import STARTING_BALANCE, ANNOUNCEMENT_ID

from bot.utils import BetTransformer

from conftest import make_interaction, make_user, sent_embed


@pytest.fixture
def bot():
    """A bot with every command registered, never connected to Discord."""
    async def build():
        client = main.BankRollBot()
        for module in (main.economy, main.admin, main.general, main.slots, main.blackjack, main.coinflip, main.duel,
                       main.feedback):
            module.setup(client)
        return client
    return asyncio.run(build())


def command(bot, name):
    return bot.tree.get_command(name)


def test_public_commands_are_registered(bot):
    names = sorted(c.name for c in bot.tree.get_commands())
    assert names == ["badges", "bailout", "balance", "blackjack", "coinflip", "daily_reward", "duel", "feedback", "help", "leaderboard", "pay", "paystats", "profile", "slots", "updates"]


def test_public_commands_support_user_install_everywhere(bot):
    """Discord payload: integration_types 0 = server install, 1 = user install;
    contexts 0 = server, 1 = DM with the bot, 2 = group DMs / other DMs."""
    for cmd in bot.tree.get_commands():
        payload = cmd.to_dict(bot.tree)
        assert sorted(payload["integration_types"]) == [0, 1], cmd.name
        assert sorted(payload["contexts"]) == [0, 1, 2], cmd.name


def test_admin_commands_stay_server_only(monkeypatch):
    monkeypatch.setattr(main.admin, "ADMIN_GUILD_ID", 123)

    async def build():
        client = main.BankRollBot()
        main.admin.setup(client)
        return client
    client = asyncio.run(build())
    assert client.tree.get_commands() == [], "admin commands are never global"
    group = client.tree.get_command("admin", guild=discord.Object(123))
    payload = group.to_dict(client.tree)
    assert payload["integration_types"] == [0] and payload["contexts"] == [0]


def test_bet_option_accepts_text_with_suggestions(bot):
    for name in ("slots", "blackjack", "coinflip"):
        bet = next(p for p in command(bot, name).parameters if p.name == "bet")
        assert bet.type == discord.AppCommandOptionType.string and bet.autocomplete, name


def test_bet_all_and_half(bot, db):
    """'all' / 'half' are resolved against the player's balance before the game starts."""
    db.set_balance(1, 300)

    async def go():
        bet = BetTransformer()
        assert await bet.transform(make_interaction(1), "half") == 150
        assert await bet.transform(make_interaction(1), "all") == 300
        assert await bet.transform(make_interaction(1), "1.5k") == 1500
    asyncio.run(go())


def test_bet_suggestions_show_amounts(bot, db):
    db.set_balance(1, 150_000)

    async def suggest(text):
        return [(c.name, c.value) for c in await BetTransformer().autocomplete(make_interaction(1), text)]

    async def go():
        assert await suggest("") == [("all — 100,000 coins", "all"), ("half — 75,000 coins", "half")]
        assert await suggest("h") == [("half — 75,000 coins", "half")]
        assert await suggest("2k") == [("2,000 coins", "2k")]
        assert await suggest("lots") == []
    asyncio.run(go())


def test_invalid_bet_gets_a_clear_message(bot):
    async def go():
        interaction = make_interaction(1, done=False)
        await bot.on_app_command_error(interaction, main.InvalidBet("❌ Bet must be a number, `all` or `half`."))
        args, kwargs = interaction.response.send_message.call_args
        assert args[0] == "❌ Bet must be a number, `all` or `half`." and kwargs["ephemeral"] is True
    asyncio.run(go())


def test_pay(bot, db):
    async def go():
        interaction = make_interaction(1)
        await command(bot, "pay").callback(interaction, make_user(2, global_name="Bob"), 30)
        assert db.get_balance(2) == STARTING_BALANCE + 30
        for target, amount, error in [(make_user(1), 5, "yourself"), (make_user(9, bot=True), 5, "bot"), (make_user(2), 10**6, "Not enough")]:
            interaction = make_interaction(1)
            await command(bot, "pay").callback(interaction, target, amount)
            assert error in interaction.response.send_message.call_args.args[0]
    asyncio.run(go())
    assert db.get_balance(1) == STARTING_BALANCE - 30
    assert db.get_leaderboard(1)[0][2] == "Bob", "the recipient's name is stored too"


def run_leaderboard(bot, interaction, board: str = "all"):
    """/leaderboard with the board picked, so the tests don't depend on whether the season is on today."""
    async def go():
        await command(bot, "leaderboard").callback(interaction, app_commands.Choice(name=board, value=board))
        interaction.response.defer.assert_awaited()
        return interaction.followup.send.call_args.kwargs
    return asyncio.run(go())


def test_the_season_board_ranks_what_was_gained(bot, db, monkeypatch):
    from bot import season
    monkeypatch.setattr(season, "is_on", lambda now=None: True)
    for user_id, balance in ((1, 400_000), (2, 100), (3, 5000)):
        db.set_balance(user_id, balance)
        db.save_username(user_id, f"P{user_id}", "")
    db.start_season({}, "2026-12-14 00:00")
    db.credit(2, 900)
    db.credit(3, 100)
    captured = capture_card(monkeypatch)
    run_leaderboard(bot, make_interaction(1, done=False), "season")
    assert [(e.name, e.balance) for e in captured["entries"]] == [("P2", 900), ("P3", 100)], "only who gained"
    assert captured["viewer"].rank == 3 and captured["viewer"].balance == 0
    assert captured["style"]["title"] == "Winter Season" and captured["style"]["signed"] is True


def test_the_season_board_outside_the_season(bot, db, monkeypatch):
    from bot import season
    monkeypatch.setattr(season, "is_on", lambda now=None: False)
    interaction = make_interaction(1, done=False)
    asyncio.run(command(bot, "leaderboard").callback(interaction, app_commands.Choice(name="s", value="season")))
    assert "winter season" in interaction.response.send_message.call_args.args[0]


def capture_card(monkeypatch):
    """Replace drawing with a recorder of what would be drawn."""
    captured = {}

    def fake_render(entries, total_players, viewer, winter, **style):
        captured.update(entries=entries, total_players=total_players, viewer=viewer, winter=winter, style=style)
        return b"gif", b"png"
    monkeypatch.setattr(main.economy, "render_chip_leaderboard", fake_render)
    return captured


def test_leaderboard_sends_an_image_card(bot, db):
    db.set_balance(1, 900)
    db.save_username(1, "Alice", "")
    sent = run_leaderboard(bot, make_interaction(1, done=False))
    assert sent["file"].filename == "leaderboard.gif"
    assert sent["file"].fp.read(6) == b"GIF89a"


def test_leaderboard_swaps_the_gif_for_a_full_colour_still(bot, db, monkeypatch):
    db.set_balance(1, 900)
    db.save_username(1, "Alice", "")
    monkeypatch.setattr(main.economy, "RESULT_DELAY_MARGIN", 0)
    monkeypatch.setattr(main.economy, "FRAME_MS", 0)
    interaction = make_interaction(1, done=False)
    message = interaction.followup.send.return_value
    message.edit = AsyncMock()

    async def go():
        await command(bot, "leaderboard").callback(interaction, app_commands.Choice(name="all", value="all"))
        await asyncio.gather(*main.economy.STILL_SWAPS)
    asyncio.run(go())
    assert interaction.followup.send.call_args.kwargs["wait"] is True
    still = message.edit.call_args.kwargs["attachments"][0]
    assert still.filename == "leaderboard.png" and still.fp.read(4) == b"\x89PNG"


def test_leaderboard_uses_stored_data_without_user_api_calls(bot, db, monkeypatch):
    db.set_balance(1, 1_234_567)
    db.set_balance(2, 500)
    db.save_username(1, "Alice", "hash1")
    db.save_username(2, "Bob", "")
    bot.fetch_user = AsyncMock(side_effect=AssertionError("must not call the Discord API"))
    cdn = AsyncMock(return_value=b"avatar-bytes")
    monkeypatch.setattr(bot.http, "get_from_cdn", cdn)
    captured = capture_card(monkeypatch)

    run_leaderboard(bot, make_interaction(2, done=False))
    alice, bob = captured["entries"]
    assert (alice.rank, alice.name, alice.balance, alice.avatar, alice.is_viewer) == (1, "Alice", 1_234_567, b"avatar-bytes", False)
    assert (bob.rank, bob.name, bob.avatar, bob.is_viewer) == (2, "Bob", None, True)
    assert captured["viewer"] is None, "the viewer is already in the list"
    assert captured["total_players"] == 2
    cdn.assert_awaited_once_with("https://cdn.discordapp.com/avatars/1/hash1.png?size=128")


def test_leaderboard_adds_a_row_for_a_viewer_outside_the_top(bot, db, monkeypatch):
    for user_id in range(100, 112):
        db.set_balance(user_id, 1000 + user_id)
        db.save_username(user_id, f"P{user_id}", "")
    db.set_balance(1, 5)
    db.save_username(1, "Old name", "")
    captured = capture_card(monkeypatch)

    run_leaderboard(bot, make_interaction(1, done=False, user=make_user(1, global_name="Me")))
    assert len(captured["entries"]) == 10 and [e.rank for e in captured["entries"]] == list(range(1, 11))
    viewer = captured["viewer"]
    assert (viewer.rank, viewer.name, viewer.balance, viewer.is_viewer) == (13, "Me", 5, True)


def test_leaderboard_shows_levels(bot, db, monkeypatch):
    from bot import progression
    db.set_balance(1, 100)
    db.save_username(1, "Alice", "")
    for _ in range(7):
        progression.record_game(1, "coinflip", 1, 2)  # 105 XP -> level 2
    captured = capture_card(monkeypatch)
    run_leaderboard(bot, make_interaction(1, done=False))
    assert captured["entries"][0].level == 2


def test_leaderboard_looks_up_unknown_players_once(bot, db):
    db.set_balance(5, 900)
    avatar = MagicMock(key="hash5")
    user = make_user(5, global_name="Fetched")
    user.avatar = avatar
    bot.fetch_user = AsyncMock(return_value=user)

    run_leaderboard(bot, make_interaction(1, done=False))
    run_leaderboard(bot, make_interaction(1, done=False))
    bot.fetch_user.assert_awaited_once()
    assert db.get_leaderboard(1)[0][2:4] == ("Fetched", "hash5")


def test_failed_avatar_download_does_not_stop_the_card(bot, db, monkeypatch):
    db.set_balance(1, 900)
    db.save_username(1, "Alice", "gone")
    monkeypatch.setattr(bot.http, "get_from_cdn", AsyncMock(side_effect=OSError("404")))
    captured = capture_card(monkeypatch)
    run_leaderboard(bot, make_interaction(2, done=False))
    assert captured["entries"][0].avatar is None


def test_leaderboard_falls_back_to_text(bot, db, monkeypatch):
    db.set_balance(1, 1_234_567)
    db.set_balance(2, 500)
    db.save_username(1, "Alice", "")
    db.save_username(2, "Bob_*", "")

    def broken(*args):
        raise OSError("no font")
    monkeypatch.setattr(main.economy, "render_chip_leaderboard", broken)

    embed = run_leaderboard(bot, make_interaction(2, done=False))["embed"]
    assert embed.description.splitlines() == ["🥇 **Alice** — 1,234,567 coins", "🥈 **Bob\\_\\*** — 500 coins"]
    assert "Your position: #2" in embed.footer.text and "Total players: 2" in embed.footer.text


def test_leaderboard_card_draws_any_number_of_players():
    from bot.chip_leaderboard import LeaderboardEntry, render_chip_leaderboard
    for count, winter in ((1, False), (2, True), (3, False), (4, True), (10, False)):
        entries = [LeaderboardEntry(i, "小熊维尼" if i == 1 else "A" * 80, 10 ** 12 // i, 999)
                   for i in range(1, count + 1)]
        gif, still = render_chip_leaderboard(entries, count, LeaderboardEntry(99, "Me", 1, 1, is_viewer=True), winter)
        assert gif.startswith(b"GIF89a") and still[:4] == b"\x89PNG"


def test_tower_heights():
    from bot.chip_leaderboard import TOWER_MAX, TOWER_MIN, tower_heights
    assert tower_heights([100, 50, 20]) == [TOWER_MAX, TOWER_MAX // 2, TOWER_MAX // 5], "linear while #3 >= 10%"
    skewed = tower_heights([400_000, 20_000, 10_000])
    assert skewed[0] == TOWER_MAX and skewed[2] == round(TOWER_MAX * 0.025 ** 0.5), "a square root past that"
    assert tower_heights([0, -5, 0]) == [TOWER_MIN] * 3


def text_profile(bot, monkeypatch, interaction):
    """Run /profile with the image card failing, which falls back to the text embed."""
    def broken(*args):
        raise OSError("no font")
    monkeypatch.setattr(main.economy, "render_vip_card", broken)

    async def go():
        await command(bot, "profile").callback(interaction, None)
        return sent_embed(interaction.followup.send)
    return asyncio.run(go())


def test_profile_sends_an_image_card(bot, db):
    db.update_stats(1, 30, 10)

    async def go():
        interaction = make_interaction(1, done=False)
        await command(bot, "profile").callback(interaction, None)
        interaction.response.defer.assert_awaited()
        return interaction.followup.send.call_args.kwargs["file"]
    file = asyncio.run(go())
    assert file.filename == "profile.png"
    assert file.fp.read(8) == b"\x89PNG\r\n\x1a\n"


def test_profile_card_data_combines_all_games(bot, db, monkeypatch):
    db.set_balance(1, 2500)
    db.update_stats(1, 30, 10)
    db.update_stats(1, 0, 10)
    db.update_blackjack_stats(1, 50, True)
    db.claim_daily_reward(1)
    captured = {}

    def fake_render(data, avatar, material, effect, since):
        captured["data"], captured["avatar"], captured["look"] = data, avatar, (material, effect, since)
        return b"png", "png"
    monkeypatch.setattr(main.economy, "render_vip_card", fake_render)

    async def go():
        interaction = make_interaction(1, user=make_user(1, global_name="Alice"))
        interaction.user.display_avatar.with_format.return_value.with_size.return_value.read = AsyncMock(return_value=b"avatar")
        await command(bot, "profile").callback(interaction, None)
    asyncio.run(go())
    data = captured["data"]
    assert captured["avatar"] == b"avatar"
    assert (data.name, data.games, data.win_rate, data.best_win, data.streak) == ("Alice", 3, "67%", 50, 1)
    assert data.balance == 2550 and data.rank == 1
    assert captured["look"][:2] == ("black_steel", None), "the free look until the player buys one"


def test_profile_card_works_without_an_avatar(bot, db):
    db.update_stats(1, 0, 10)

    async def go():
        interaction = make_interaction(1)
        read = interaction.user.display_avatar.with_format.return_value.with_size.return_value.read
        read.side_effect = discord.DiscordException("avatar unavailable")
        await command(bot, "profile").callback(interaction, None)
        return interaction.followup.send.call_args.kwargs["file"]
    assert asyncio.run(go()).filename == "profile.png"


def test_profile_falls_back_to_text(bot, db, monkeypatch):
    db.set_balance(1, 2500)
    db.update_stats(1, 30, 10, [["🍒"] * 3] * 3)
    db.update_blackjack_stats(1, 10, True)
    embed = text_profile(bot, monkeypatch, make_interaction(1, user=make_user(1, global_name="Alice")))
    assert embed.title == "🪙 Alice"
    assert embed.description.startswith("**Rookie** · Level 1\n")
    assert [f.name for f in embed.fields] == ["💰 Wallet", f"🏅 Badges (0/{len(BADGES)})", "📊 Stats"]
    assert "2,500" in embed.fields[0].value and "Rank #1" in embed.fields[0].value
    assert "None yet" in embed.fields[1].value and "🔒 Next:" in embed.fields[1].value
    assert "Lucky symbol 🍒" in embed.fields[2].value
    assert "**Blackjack** — 1 game ·" in embed.fields[2].value


def test_text_profile_shows_level_badges_and_favorite_game(bot, db, monkeypatch):
    from bot import progression
    db.set_balance(1, 500)
    for _ in range(8):  # 8 slot wins -> 8 * 15 = 120 XP -> level 2
        db.update_stats(1, 30, 10)
        progression.record_game(1, "slots", 10, 30)
    progression.record_game(1, "blackjack", 10, 20, natural=True)
    db.update_blackjack_stats(1, 10, True)
    embed = text_profile(bot, monkeypatch, make_interaction(1, user=make_user(1, global_name="Alice")))
    assert "Level 2" in embed.description and "35 / 200 XP" in embed.description
    assert embed.fields[1].name == f"🏅 Badges (2/{len(BADGES)})"
    assert "🍀 First Win" in embed.fields[1].value and "🃏 Natural 21" in embed.fields[1].value
    assert "Favorite game: **Slots**" in embed.fields[2].value
    assert "📅 Playing since" in embed.fields[2].value


def test_badges_command(bot, db):
    db.award_badges(1, ["first_win"], "2026-10-30")

    async def go():
        interaction = make_interaction(1, done=False, user=make_user(1, global_name="Alice"))
        await command(bot, "badges").callback(interaction, None)
        assert interaction.response.send_message.call_args.kwargs["ephemeral"] is True
        return sent_embed(interaction.response.send_message)
    embed = asyncio.run(go())
    assert embed.title == f"🏅 Alice's badges — 1 / {len(BADGES)}"
    assert "🍀 **First Win** — Win any game" in embed.description
    assert "🔒 **Explorer**" in embed.description


def test_announcement_once_per_server(bot):
    async def completion(interaction):
        await bot.on_app_command_completion(interaction, None)
        return interaction.followup.send

    async def go():
        first = await completion(make_interaction(1, guild_id=100))
        assert first.await_count == 1 and first.call_args.kwargs["ephemeral"] is False
        assert (await completion(make_interaction(2, guild_id=100))).await_count == 0
        assert (await completion(make_interaction(1, guild_id=200))).await_count == 1
        dm = await completion(make_interaction(3, guild_id=None))
        assert dm.call_args.kwargs["ephemeral"] is True
        assert (await completion(make_interaction(4, guild_id=300, done=False))).await_count == 0
    asyncio.run(go())
    assert ANNOUNCEMENT_ID


def test_announcement_via_user_install_is_private_and_per_user(bot):
    """In a server where only the player has the bot (User Install), the server isn't marked as announced."""
    async def completion(interaction):
        await bot.on_app_command_completion(interaction, None)
        return interaction.followup.send

    async def go():
        first = await completion(make_interaction(1, guild_id=500, guild_installed=False))
        assert first.await_count == 1 and first.call_args.kwargs["ephemeral"] is True
        assert (await completion(make_interaction(1, guild_id=500, guild_installed=False))).await_count == 0
        assert (await completion(make_interaction(2, guild_id=500, guild_installed=False))).await_count == 1
        public = await completion(make_interaction(3, guild_id=500))  # the server later installs the bot
        assert public.await_count == 1 and public.call_args.kwargs["ephemeral"] is False
    asyncio.run(go())


def test_daily_reward_command(bot, db):
    async def claim(user_id):
        interaction = make_interaction(user_id, done=False)
        await command(bot, "daily_reward").callback(interaction)
        return interaction.response.send_message

    async def go():
        first = await claim(1)
        embed = sent_embed(first)
        assert first.call_args.kwargs["ephemeral"] is True
        assert embed.title == "🎁 +50 coins!" and "Welcome" in embed.description
        assert [f.value for f in embed.fields] == ["1 day", "150"]
        assert "55 coins" in embed.footer.text

        again = sent_embed(await claim(1))
        assert again.title == "⏳ Already claimed today" and "55" in again.description
    asyncio.run(go())


def test_text_profile_shows_active_streak(bot, db, monkeypatch):
    db.claim_daily_reward(1)
    db.update_stats(1, 0, 10)
    embed = text_profile(bot, monkeypatch, make_interaction(1, done=False))
    assert "🔥 1 day streak" in embed.fields[0].value


def test_names_are_remembered_after_commands(bot, db):
    db.credit(1, 0)
    user = make_user(1, global_name="First")

    async def go():
        await bot.on_app_command_completion(make_interaction(user=user, guild_id=None), None)
        user.global_name = "Second"
        await bot.on_app_command_completion(make_interaction(user=user, guild_id=None), None)
    asyncio.run(go())
    assert db.get_leaderboard(1)[0][2] == "Second"
    assert bot.known_names[1] == ("Second", "")


def test_help_embed_lists_payouts(bot):
    async def go():
        interaction = make_interaction(1)
        await command(bot, "help").callback(interaction)
        return sent_embed(interaction.response.send_message)
    embed = asyncio.run(go())
    assert "1–100,000 coins, or `all` / `half`" in embed.fields[0].value
    assert "🍋🍋🍋 — **1x**" in embed.fields[2].value
    assert [f.name for f in embed.fields][-2:] == ["🌍 Play anywhere", "📜 Links"]
    assert "Privacy Policy" in embed.fields[-1].value
    assert "Add to My Apps" in embed.fields[-2].value


def test_announcement_embed():
    embed = main.general.build_announcement_embed()
    assert embed.title == "❄️ Bankroll v4.0: Winter edition"
    assert [f.name for f in embed.fields] == ["🎁 Winter calendar", "🏆 Winter season", "💳 Shop"]
    assert "/advent" in embed.fields[0].value and "/leaderboard" in embed.fields[1].value
    assert "/shop" in embed.fields[2].value
    assert len(embed) <= 6000, "within Discord's embed size limit"
