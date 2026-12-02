"""
Daily database backups.

Once a day the database is copied with SQLite's backup API (safe while the bot keeps writing), gzipped and
kept next to the database in backups/ (the last BACKUP_KEEP), and the file is sent to the bot's owners in
DMs, so a copy also lives outside Railway: the DM history is the long-term archive, the copies on the volume
are for a quick restore on the server itself.
"""

import asyncio
import gzip
import logging
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta, timezone

import discord

from .config import BACKUP_DM, BACKUP_HOUR_UTC, BACKUP_KEEP, DB_FILE

logger = logging.getLogger(__name__)

DM_LIMIT = 9 * 1024 * 1024  # Discord takes files up to 10 MB from bots; leave room


def backup_dir() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(DB_FILE)), "backups")


def make_backup(now: datetime | None = None, folder: str | None = None, keep: int = BACKUP_KEEP) -> str:
    """Copy the database into a gzipped file, delete all but the newest `keep` backups, return the new path."""
    now = now or datetime.now(timezone.utc)
    folder = folder or backup_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"bot_data-{now:%Y-%m-%d-%H%M}.db.gz")
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "bot_data.db")
        source, target = sqlite3.connect(DB_FILE, timeout=10), sqlite3.connect(copy)
        try:
            source.backup(target)
        finally:
            target.close()
            source.close()
        with open(copy, "rb") as raw, gzip.open(path, "wb") as packed:
            shutil.copyfileobj(raw, packed)
    backups = sorted(name for name in os.listdir(folder) if name.startswith("bot_data-") and name.endswith(".db.gz"))
    for old in backups[:-keep] if keep > 0 else []:
        os.remove(os.path.join(folder, old))
    return path


def players_in(path: str) -> int:
    """How many accounts the backup holds, for the DM: a quick sign that it isn't empty."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, "check.db")
        with gzip.open(path, "rb") as packed, open(copy, "wb") as raw:
            shutil.copyfileobj(packed, raw)
        conn = sqlite3.connect(copy)
        try:
            return conn.execute("SELECT COUNT(*) FROM currency").fetchone()[0]
        finally:
            conn.close()


async def send_backup(client: discord.Client, path: str):
    """DM the backup file to every owner."""
    from .commands.feedback import owner_ids
    size = os.path.getsize(path)
    players = await asyncio.to_thread(players_in, path)
    text = (f"🗄️ Database backup · {os.path.basename(path)} · {size / 1024:,.0f} KB · {players:,} players\n"
            "To restore: unzip it, stop the bot, put it in place of bot_data.db on the volume, start the bot.")
    for owner_id in await owner_ids(client):
        try:
            owner = client.get_user(owner_id) or await client.fetch_user(owner_id)
            if size > DM_LIMIT:
                await owner.send(f"{text}\n⚠️ It's too big for Discord now, so it's only on the volume.")
            else:
                await owner.send(text, file=discord.File(path))
        except discord.HTTPException:
            logger.warning("Couldn't DM the database backup to %d", owner_id)


def made_today(now: datetime | None = None, folder: str | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    folder = folder or backup_dir()
    prefix = f"bot_data-{now:%Y-%m-%d}-"
    return os.path.isdir(folder) and any(name.startswith(prefix) for name in os.listdir(folder))


def seconds_until_next(now: datetime | None = None, hour: int = BACKUP_HOUR_UTC) -> float:
    now = now or datetime.now(timezone.utc)
    nxt = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if nxt <= now:
        nxt += timedelta(days=1)
    return (nxt - now).total_seconds()


async def back_up(client: discord.Client):
    try:
        path = await asyncio.to_thread(make_backup)
        logger.info("Database backed up to %s", path)
        if BACKUP_DM:
            await send_backup(client, path)
    except Exception:
        logger.exception("The database backup failed")


async def keep_backing_up(client: discord.Client):
    """
    Background task: a backup every day at BACKUP_HOUR_UTC, and one right after a start if there's none from
    today yet (so the first deploy shows at once that backups work, and restarts don't send duplicates).
    """
    await client.wait_until_ready()
    if not made_today():
        await back_up(client)
    while True:
        await asyncio.sleep(seconds_until_next())
        await back_up(client)
