import asyncio
import gzip
import os
import sqlite3
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from bot import backup


@pytest.fixture
def folder(db, tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "DB_FILE", db.DB_FILE)
    return str(tmp_path / "backups")


def restored(path, tmp_path):
    copy = tmp_path / "restored.db"
    with gzip.open(path, "rb") as packed:
        copy.write_bytes(packed.read())
    return sqlite3.connect(copy)


def test_a_backup_holds_the_data(db, folder, tmp_path):
    db.set_balance(1, 1234)
    db.set_balance(2, 99)
    path = backup.make_backup(datetime(2026, 12, 3, 3, tzinfo=timezone.utc), folder)
    assert os.path.basename(path) == "bot_data-2026-12-03-0300.db.gz"
    assert restored(path, tmp_path).execute("SELECT balance FROM currency WHERE user_id = 1").fetchone() == (1234,)
    assert backup.players_in(path) == 2


def test_only_the_newest_backups_are_kept(db, folder):
    for day in range(1, 6):
        backup.make_backup(datetime(2026, 12, day, 3, tzinfo=timezone.utc), folder, keep=3)
    assert sorted(os.listdir(folder)) == [f"bot_data-2026-12-0{day}-0300.db.gz" for day in (3, 4, 5)]


def test_the_backup_is_sent_to_every_owner(db, folder, monkeypatch):
    db.set_balance(1, 10)
    path = backup.make_backup(folder=folder)
    owners = {7: MagicMock(), 8: MagicMock()}
    for owner in owners.values():
        owner.send = AsyncMock()
    client = MagicMock()
    client.get_user = owners.get
    monkeypatch.setattr("bot.commands.feedback.owner_ids", AsyncMock(return_value={7, 8}))
    asyncio.run(backup.send_backup(client, path))
    for owner in owners.values():
        text = owner.send.call_args.args[0]
        assert "1 players" in text and "KB" in text
        assert owner.send.call_args.kwargs["file"].filename.endswith(".db.gz")


def test_too_big_for_discord(db, folder, monkeypatch):
    path = backup.make_backup(folder=folder)
    monkeypatch.setattr(backup, "DM_LIMIT", 10)
    owner = MagicMock()
    owner.send = AsyncMock()
    client = MagicMock()
    client.get_user = lambda _: owner
    monkeypatch.setattr("bot.commands.feedback.owner_ids", AsyncMock(return_value={7}))
    asyncio.run(backup.send_backup(client, path))
    assert "too big" in owner.send.call_args.args[0] and "file" not in owner.send.call_args.kwargs


def test_made_today(db, folder):
    today = datetime(2026, 12, 3, 10, tzinfo=timezone.utc)
    assert not backup.made_today(today, folder), "no folder yet"
    backup.make_backup(datetime(2026, 12, 2, 3, tzinfo=timezone.utc), folder)
    assert not backup.made_today(today, folder)
    backup.make_backup(datetime(2026, 12, 3, 3, tzinfo=timezone.utc), folder)
    assert backup.made_today(today, folder)


# ---------- restoring ----------

def backup_bytes(db, folder, balance=500):
    db.set_balance(1, balance)
    path = backup.make_backup(folder=folder)
    return open(path, "rb").read()


def test_check_a_backup(db, folder, tmp_path):
    data = backup_bytes(db, folder)
    checked = backup.check_backup(data, str(tmp_path))
    assert (checked.players, checked.total_coins) == (1, 500)
    raw = gzip.decompress(data)
    assert backup.check_backup(raw, str(tmp_path)).players == 1, "an unzipped .db works too"


@pytest.mark.parametrize("data, message", [
    (b"hello there", "isn't a database backup"),
    (b"\x1f\x8b broken", "won't unpack"),
])
def test_not_a_backup(tmp_path, data, message):
    with pytest.raises(backup.BadBackup, match=message):
        backup.check_backup(data, str(tmp_path))


def test_a_database_that_isnt_the_bots(tmp_path):
    other = tmp_path / "other.db"
    conn = sqlite3.connect(other)
    conn.execute("CREATE TABLE notes (text TEXT)")
    conn.commit()
    conn.close()
    with pytest.raises(backup.BadBackup, match="no player accounts"):
        backup.check_backup(other.read_bytes(), str(tmp_path))


def test_restore_brings_the_old_data_back(db, folder, tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "backup_dir", lambda: folder)
    data = backup_bytes(db, folder, balance=500)
    db.set_balance(1, 99_999)                       # what a bug did after the backup
    db.set_balance(2, 10)
    checked = backup.check_backup(data, str(tmp_path))
    saved = backup.restore(checked)
    assert db.get_balance(1) == 500 and db.get_balance(2) == db.STARTING_BALANCE, "player 2 came later"
    assert os.path.basename(saved).startswith("before-restore-")
    before = backup.check_backup(open(saved, "rb").read(), str(tmp_path))
    assert before.total_coins == 99_999 + 10, "the database from before the restore is kept"


def test_an_old_backup_gets_the_new_tables(db, folder, tmp_path, monkeypatch):
    monkeypatch.setattr(backup, "backup_dir", lambda: folder)
    data = backup_bytes(db, folder)
    unpacked = backup.check_backup(data, str(tmp_path))
    conn = sqlite3.connect(unpacked.path)
    conn.execute("DROP TABLE feedback")              # as if the backup predates /feedback
    conn.commit()
    conn.close()
    backup.restore(unpacked)
    db.save_feedback(1, "Alice", "idea", "DMs", "works", 300)


def test_storage_report(db, folder, monkeypatch):
    monkeypatch.setattr(backup, "backup_dir", lambda: folder)
    backup.make_backup(folder=folder)
    report = backup.storage_report()
    assert report["database"] > 0 and report["backups"] == 1 and report["disk_total"] > report["disk_used"] > 0
    assert [backup.size_text(n) for n in (500, 229_376, 524 * 1024 * 1024, 5 * 1024 ** 3)] == \
        ["500 B", "224 KB", "524.0 MB", "5.0 GB"]


def test_restore_command(db, folder, tmp_path, monkeypatch):
    import discord
    import main
    from conftest import make_interaction

    monkeypatch.setattr(backup, "backup_dir", lambda: folder)
    monkeypatch.setattr(main.admin, "ADMIN_GUILD_ID", 123)
    data = backup_bytes(db, folder, balance=700)
    db.set_balance(1, 5)
    attachment = MagicMock(size=len(data), filename="bot_data-2026-12-03-0300.db.gz")
    attachment.read = AsyncMock(return_value=data)

    async def go():
        client = main.BankRollBot()
        main.admin.setup(client)
        group = client.tree.get_command("admin", guild=discord.Object(123))
        interaction = make_interaction(42, done=False)
        await group.get_command("restore").callback(interaction, attachment)
        sent = interaction.followup.send.call_args.kwargs
        assert "Players: **1**" in sent["embed"].description
        assert db.get_balance(1) == 5, "nothing changes before the confirmation"
        press = make_interaction(42, done=False)
        await sent["view"].confirm.callback(press)
        return press.edit_original_response.call_args.kwargs["content"]
    assert asyncio.run(go()).startswith("✅ Restored")
    assert db.get_balance(1) == 700


def test_restore_command_refuses_junk(db, monkeypatch):
    import discord
    import main
    from conftest import make_interaction

    monkeypatch.setattr(main.admin, "ADMIN_GUILD_ID", 123)
    attachment = MagicMock(size=100, filename="cat.png")
    attachment.read = AsyncMock(return_value=b"\x89PNG not a db")

    async def go():
        client = main.BankRollBot()
        main.admin.setup(client)
        interaction = make_interaction(42, done=False)
        await client.tree.get_command("admin", guild=discord.Object(123)).get_command("restore").callback(
            interaction, attachment)
        return interaction.followup.send.call_args.args[0]
    assert "Nothing was changed" in asyncio.run(go())


def test_old_backups_go_after_30_days_whatever_their_count(db, folder):
    old = backup.make_backup(datetime(2026, 12, 1, 3, tzinfo=timezone.utc), folder, prefix="before-restore")
    os.utime(old, (0, 0))  # as if it were written long ago
    backup.make_backup(folder=folder)
    assert not os.path.exists(old)


def test_old_backup_dms_are_deleted(monkeypatch):
    bot_user = object()
    now = datetime(2026, 12, 31, tzinfo=timezone.utc)

    def message(name, author=bot_user):
        msg = MagicMock(author=author, attachments=[MagicMock(filename=name)])
        msg.delete = AsyncMock()
        return msg
    old_backup, old_note, someone_else = message("bot_data-2026-11-01-0300.db.gz"), message("notes.txt"), \
        message("bot_data-2026-11-02-0300.db.gz", author=object())
    asked = {}

    async def history(limit, before):
        asked["before"] = before
        for msg in (old_backup, old_note, someone_else):
            yield msg
    owner = MagicMock()
    owner.dm_channel.history = history
    client = MagicMock(user=bot_user)
    assert asyncio.run(backup.delete_old_backup_dms(client, owner, days=30, now=now)) == 1
    assert asked["before"] == datetime(2026, 12, 1, tzinfo=timezone.utc)
    old_backup.delete.assert_awaited_once()
    old_note.delete.assert_not_awaited()
    someone_else.delete.assert_not_awaited()


def test_delete_user_removes_every_row_about_them(db):
    db.set_balance(1, 500)
    db.set_balance(2, 500)
    db.transfer(1, 2, 100)
    db.save_feedback(1, "Alice", "idea", "DMs", "hi", 300)
    db.record_game_result(1, "slots", True, 10, 10, "2026-12-04", bet=10)
    found = db.count_player_data(1)
    assert {"currency", "feedback", "pay_totals", "game_stats"} <= found.keys()
    deleted = db.delete_user(1)
    assert deleted == found
    assert db.count_player_data(1) == {}
    assert db.get_balance(2) == 600, "coins they sent stay with whoever got them"


def test_delete_user_command(db, monkeypatch):
    import discord
    import main
    from conftest import make_interaction, make_user

    monkeypatch.setattr(main.admin, "ADMIN_GUILD_ID", 123)
    db.set_balance(7, 900)

    async def go():
        client = main.BankRollBot()
        main.admin.setup(client)
        group = client.tree.get_command("admin", guild=discord.Object(123))
        interaction = make_interaction(42, done=False)
        await group.get_command("delete_user").callback(interaction, make_user(7))
        sent = interaction.response.send_message.call_args.kwargs
        assert "currency" in sent["embed"].description and db.get_balance(7) == 900, "nothing before the button"
        press = make_interaction(42, done=False)
        await sent["view"].confirm.callback(press)
        return press.response.edit_message.call_args.kwargs["content"]
    assert asyncio.run(go()).startswith("🗑️ Deleted")
    assert db.count_player_data(7) == {}


def test_next_backup_time():
    at = datetime(2026, 12, 3, 1, 30, tzinfo=timezone.utc)
    assert backup.seconds_until_next(at, hour=3) == 90 * 60
    assert backup.seconds_until_next(datetime(2026, 12, 3, 3, tzinfo=timezone.utc), hour=3) == 24 * 3600
