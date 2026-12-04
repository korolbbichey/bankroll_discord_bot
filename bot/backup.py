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
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import discord

from .config import BACKUP_DM, BACKUP_DM_DAYS, BACKUP_HOUR_UTC, BACKUP_KEEP, DB_FILE

logger = logging.getLogger(__name__)

DM_LIMIT = 9 * 1024 * 1024  # Discord takes files up to 10 MB from bots; leave room


def backup_dir() -> str:
    return os.path.join(os.path.dirname(os.path.abspath(DB_FILE)), "backups")


def make_backup(now: datetime | None = None, folder: str | None = None, keep: int = BACKUP_KEEP,
                prefix: str = "bot_data") -> str:
    """
    Copy the database into a gzipped file, delete all but the newest `keep` backups with the same prefix,
    return the new path. The copies taken before a restore use their own prefix, so they never push out the
    daily ones (and the other way round).
    """
    now = now or datetime.now(timezone.utc)
    folder = folder or backup_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{prefix}-{now:%Y-%m-%d-%H%M}.db.gz")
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
    backups = sorted(name for name in os.listdir(folder) if name.startswith(f"{prefix}-") and name.endswith(".db.gz"))
    for old in backups[:-keep] if keep > 0 else []:
        os.remove(os.path.join(folder, old))
    oldest = now.timestamp() - BACKUP_DM_DAYS * 86400  # whatever the count, none older than the policy allows
    for name in os.listdir(folder):
        full = os.path.join(folder, name)
        if name.endswith(".db.gz") and full != path and os.path.getmtime(full) < oldest:
            os.remove(full)
    return path


# ---------- restoring a backup (/admin restore) ----------

class BadBackup(Exception):
    """The file can't be restored; the message says why, for the owner."""


@dataclass
class CheckedBackup:
    path: str          # the unpacked database, in a temporary folder
    players: int
    total_coins: int
    last_activity: str | None  # the newest day with a game, for "a backup from about when"


def check_backup(data: bytes, folder: str) -> CheckedBackup:
    """
    Unpack (if gzipped) and check an uploaded backup: a SQLite database that passes its integrity check and
    has the bot's accounts. Written to `folder` (a temporary one the caller cleans up).
    """
    if data[:2] == b"\x1f\x8b":
        try:
            data = gzip.decompress(data)
        except (OSError, EOFError) as error:
            raise BadBackup(f"It looks gzipped but won't unpack: {error}") from None
    if not data.startswith(b"SQLite format 3\x00"):
        raise BadBackup("This isn't a database backup: send the .db.gz file from the backup DM.")
    path = os.path.join(folder, "restore.db")
    with open(path, "wb") as file:
        file.write(data)
    conn = sqlite3.connect(path)
    try:
        try:
            result = conn.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.DatabaseError as error:
            raise BadBackup(f"The database is damaged: {error}") from None
        if result != "ok":
            raise BadBackup(f"The database is damaged: {result}")
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "currency" not in tables:
            raise BadBackup("This database has no player accounts, so it isn't one of the bot's backups.")
        players, coins = conn.execute("SELECT COUNT(*), COALESCE(SUM(balance), 0) FROM currency").fetchone()
        last = conn.execute("SELECT MAX(day) FROM player_days").fetchone()[0] if "player_days" in tables else None
    finally:
        conn.close()
    return CheckedBackup(path, players, coins, last)


def restore(checked: CheckedBackup, now: datetime | None = None) -> str:
    """
    Save the current database as a "before-restore" backup, then overwrite it with the checked one through
    SQLite's backup API (safe while the bot runs: other connections just wait), and bring it up to the current
    schema in case the backup is older than the code. Returns the path of the "before-restore" copy.
    """
    from .database import init_db
    saved = make_backup(now, prefix="before-restore")
    source, target = sqlite3.connect(checked.path), sqlite3.connect(DB_FILE, timeout=30)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    init_db()
    return saved


# ---------- storage, for /admin stats ----------

def storage_report() -> dict:
    """Sizes in bytes: the database, its WAL, the backups on the volume, and the disk the database is on."""
    def size(path):
        return os.path.getsize(path) if os.path.exists(path) else 0
    folder = backup_dir()
    backups = [os.path.join(folder, name) for name in os.listdir(folder)] if os.path.isdir(folder) else []
    disk = shutil.disk_usage(os.path.dirname(os.path.abspath(DB_FILE)))
    return {"database": size(DB_FILE), "wal": size(DB_FILE + "-wal"), "backups": len(backups),
            "backups_size": sum(size(path) for path in backups), "disk_used": disk.used, "disk_total": disk.total}


def size_text(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit in ("B", "KB") else f"{n:,.1f} {unit}"
        n /= 1024
    return f"{n:,.1f} GB"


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
            "To restore it: `/admin restore` with this file.")
    for owner_id in await owner_ids(client):
        try:
            owner = client.get_user(owner_id) or await client.fetch_user(owner_id)
            if size > DM_LIMIT:
                await owner.send(f"{text}\n⚠️ It's too big for Discord now, so it's only on the volume.")
            else:
                await owner.send(text, file=discord.File(path))
            await delete_old_backup_dms(client, owner)
        except discord.HTTPException:
            logger.warning("Couldn't DM the database backup to %d", owner_id)


def is_backup_dm(message: discord.Message, bot_user) -> bool:
    return message.author == bot_user and any(a.filename.startswith("bot_data-") and a.filename.endswith(".db.gz")
                                              for a in message.attachments)


async def delete_old_backup_dms(client: discord.Client, owner, days: int = BACKUP_DM_DAYS, now: datetime | None = None):
    """
    Delete the bot's own backup messages older than `days` from an owner's DMs. The privacy policy promises that
    backups, and with them a deleted player's data, are gone after that long. Returns how many were deleted.
    """
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    channel = owner.dm_channel or await owner.create_dm()
    deleted = 0
    async for message in channel.history(limit=None, before=cutoff):
        if is_backup_dm(message, client.user):
            try:
                await message.delete()
                deleted += 1
            except discord.HTTPException:
                logger.warning("Couldn't delete an old backup DM %d", message.id)
    if deleted:
        logger.info("Deleted %d backup DM(s) older than %d days", deleted, days)
    return deleted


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
