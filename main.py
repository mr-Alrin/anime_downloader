


import sys, asyncio, shutil, os

import bot.config
from pyrogram import idle
from bot.config import (
    API_ID, API_HASH, BOT_TOKEN, BASE_DIR,
    MAX_DOWNLOAD_WORKERS, MAX_UPLOAD_PARALLEL, MAX_BATCH_WORKERS,
    ARIA2C_BIN, FFMPEG_BIN, FFPROBE_BIN
)
import bot.config as _cfg
from bot.database import db, load_db, save_db
from bot.bot_instance import bot as client
from bot.services import workers
import bot.handlers


def startup_diagnostics():
    print("\n🔎 STARTUP CHECK")
    print(f"🐍 Python: {sys.version.split()[0]}")
    print(f"📁 Base directory: {BASE_DIR}")
    for name, path in {"aria2c": ARIA2C_BIN, "ffmpeg": FFMPEG_BIN, "ffprobe": FFPROBE_BIN}.items():
        if shutil.which(path) or os.path.isfile(path):
            print(f"✅ {name}: {path}")
        else:
            print(f"⚠️ {name}: not found yet ({path})")
    if not API_HASH or not BOT_TOKEN:
        raise RuntimeError("API_HASH and BOT_TOKEN must be set in environment / .env")
    print(f"⚙️ Workers: downloads={MAX_DOWNLOAD_WORKERS}, uploads={MAX_UPLOAD_PARALLEL}, batches={MAX_BATCH_WORKERS}")


async def main():
    print("\n" + "="*50)
    print("🎌 ANIME AUTO DOWNLOADER v12.0")
    print("="*50)

    startup_diagnostics()
    load_db()
    print(f"👑 Owner: {db['owner_id']}")
    print(f"📊 Users: {len(db['users'])} | Series: {len(db['monitored'])}")

    # Single-process guard (6 Dec 2026): two bots on one session/DB
    # freeze each other (seen twice: duplicate PIDs fighting over the
    # same Telegram session + sqlite DB). bot.pid lives in BASE_DIR;
    # a stale PID (dead process, e.g. after pkill -9) never blocks.
    _pid_file = os.path.join(BASE_DIR, "bot.pid")
    try:
        if os.path.isfile(_pid_file):
            with open(_pid_file) as _pf:
                _old_pid = int(_pf.read().strip())
            try:
                os.kill(_old_pid, 0)
                print(f"❌ Another bot is already running (PID {_old_pid}). Exiting.")
                sys.exit(1)
            except ProcessLookupError:
                pass  # stale pid file, safe to continue
            except PermissionError:
                print(f"❌ Another bot is already running (PID {_old_pid}). Exiting.")
                sys.exit(1)
    except SystemExit:
        raise
    except Exception:
        pass
    try:
        with open(_pid_file, "w") as _pf:
            _pf.write(str(os.getpid()))
    except Exception as e:
        print(f"⚠️ Could not write pid file: {e}")

    await client.start()
    me = await client.get_me()
    _cfg.BOT_USERNAME = me.username
    print(f"✅ @{_cfg.BOT_USERNAME}")

    try:
        from pyrogram import types as _types
        from bot.utils.font import font as _font
        await client.set_bot_commands([
            _types.BotCommand("start", _font("Start the bot")),
            _types.BotCommand("anime", _font("Search anime by name")),
            _types.BotCommand("links", _font("Find anime links on all sites")),
            _types.BotCommand("batch", _font("Batch download episodes")),
            _types.BotCommand("set", _font("Monitor an anime")),
            _types.BotCommand("set_channel", _font("Set channel for an anime")),
            _types.BotCommand("set_thumb", _font("Set thumbnail for an anime")),
            _types.BotCommand("set_monitor", _font("Monitor anime on all sites")),
            _types.BotCommand("set_rename", _font("Set rename template for an anime")),
            _types.BotCommand("list", _font("Your monitored list")),
            _types.BotCommand("website", _font("Monitored anime with details")),
            _types.BotCommand("status", _font("Your status")),
            _types.BotCommand("cancel", _font("Cancel an active task")),
            _types.BotCommand("l0", _font("Leech a direct link")),
            _types.BotCommand("thum", _font("Set a thumbnail (reply to image)")),
            _types.BotCommand("setcaption", _font("Set a custom caption")),
            _types.BotCommand("delcaption", _font("Delete your custom caption")),
            _types.BotCommand("seecaption", _font("See your custom caption")),
            _types.BotCommand("del", _font("Delete a monitored anime")),
            _types.BotCommand("time", _font("Set monitor check interval")),
            _types.BotCommand("dashboard", _font("Bot dashboard and stats")),
            _types.BotCommand("delthum", _font("Delete a custom thumbnail")),
            _types.BotCommand("seethum", _font("See your custom thumbnails")),
            _types.BotCommand("cleanup", _font("Cleanup your data")),
            _types.BotCommand("free", _font("Open bot for all users")),
            _types.BotCommand("unfree", _font("Close bot to premium only")),
            _types.BotCommand("pm", _font("Give premium to a user")),
            _types.BotCommand("pm_remov", _font("Remove premium from a user")),
            _types.BotCommand("repm", _font("Remove premium from a user")),
            _types.BotCommand("pmlist", _font("List premium users")),
            _types.BotCommand("admin", _font("Admin panel")),
            _types.BotCommand("radmin", _font("Remove an admin")),
            _types.BotCommand("seeadmin", _font("List admins")),
            _types.BotCommand("reset", _font("Reset bot data")),
            _types.BotCommand("ban", _font("Ban a user")),
            _types.BotCommand("unban", _font("Unban a user")),
            _types.BotCommand("seeban", _font("List banned users")),
            _types.BotCommand("npcleanup", _font("Cleanup non-premium users")),
            _types.BotCommand("gstatus", _font("Global bot status")),
            _types.BotCommand("cleanupspace", _font("Clean download space")),
            _types.BotCommand("broadcast", _font("Broadcast a message")),
            _types.BotCommand("backup", _font("Backup the database")),
            _types.BotCommand("log", _font("Recent bot logs")),
            _types.BotCommand("restore", _font("Restore the database")),
            _types.BotCommand("update", _font("Update bot from GitHub")),
            _types.BotCommand("domain", _font("Change site domains")),
            _types.BotCommand("help", _font("All commands")),
        ])
        print("✅ Bot command menu set")
    except Exception as e:
        print(f"⚠️ Could not set bot commands: {e}")

    try:
        from bot.utils.font import font as _font
        await client.send_message(
            db['owner_id'],
            _font("✅ Bot restarted. Anime Auto Downloader is live.")
        )
        print("✅ Restart notice sent to admin")
    except Exception as e:
        print(f"⚠️ Could not send restart notice: {e}")

    for i in range(MAX_DOWNLOAD_WORKERS):
        asyncio.create_task(workers.download_worker(i))
    print(f"⚙️ {MAX_DOWNLOAD_WORKERS} download workers")

    asyncio.create_task(workers.monitor())
    asyncio.create_task(workers.auto_cleanup())
    asyncio.create_task(workers.thumb_cleanup())
    asyncio.create_task(workers.premium_expiry_monitor())
    asyncio.create_task(workers.backup_scheduler())
    print("🔄 Background tasks started")

    print(f"\n🟢 Message Worker: Always Free")
    print(f"🔵 Download Workers: {MAX_DOWNLOAD_WORKERS}")
    print(f"🟡 Batch Workers: {MAX_BATCH_WORKERS}")
    print(f"📤 Upload Slots: {MAX_UPLOAD_PARALLEL}")
    print("="*50 + "\n")

    await idle()
    save_db()
    try:
        if os.path.isfile(_pid_file):
            os.remove(_pid_file)
    except Exception:
        pass
    await client.stop()


if __name__ == "__main__":
    asyncio.run(main())
