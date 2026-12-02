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


def test_next_backup_time():
    at = datetime(2026, 12, 3, 1, 30, tzinfo=timezone.utc)
    assert backup.seconds_until_next(at, hour=3) == 90 * 60
    assert backup.seconds_until_next(datetime(2026, 12, 3, 3, tzinfo=timezone.utc), hour=3) == 24 * 3600
