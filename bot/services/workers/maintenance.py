




import os
import time
import asyncio
import traceback
from datetime import datetime, timedelta

from pyrogram import enums

from bot.bot_instance import bot
from bot.config import (
    BACKUP_TIMES, DOWNLOAD_DIR, THUMB_DIR,
    FILE_CLEANUP_TIME, WORKER_STUCK_TIME
)
from bot.database import db, save_db, active_downloads
from bot.utils import fmt_time, is_owner, is_admin, cleanup_old_backups
from bot.utils.font import font


THUMB_INACTIVE_DAYS = 30



_sf = False
_rf = False





async def auto_cleanup():
    while True:
        try:
            if _sf or _rf:
                break

            now = time.time()
            for task_id, task in list(active_downloads.items()):
                if now - getattr(task, 'created_at', now) > WORKER_STUCK_TIME:
                    if task.status not in ["completed", "failed"]:
                        task.status = "timeout"
                        for sub in task.subscribers:
                            try:
                                await bot.send_message(sub['chat_id'], font("❌ Your download took too long and stopped. Please try again."))
                            except:
                                pass
                        task.cleanup()
                        del active_downloads[task_id]

            for d in [DOWNLOAD_DIR, THUMB_DIR]:
                if os.path.exists(d):
                    for f in os.listdir(d):
                        try:
                            fp = os.path.join(d, f)
                            if os.path.isfile(fp) and now - os.path.getmtime(fp) > FILE_CLEANUP_TIME:
                                os.unlink(fp)
                        except:
                            pass

            await asyncio.sleep(300)
        except:
            await asyncio.sleep(60)


async def thumb_cleanup():
    while True:
        try:
            if _sf or _rf:
                break

            now = time.time()
            inactive_time = THUMB_INACTIVE_DAYS * 24 * 60 * 60

            for uid in list(db.get('thumb_last_used', {}).keys()):
                for anime in list(db['thumb_last_used'].get(uid, {}).keys()):
                    last_used = db['thumb_last_used'][uid].get(anime, 0)
                    if now - last_used > inactive_time:
                        if uid in db.get('thumbnails', {}) and anime in db['thumbnails'][uid]:
                            del db['thumbnails'][uid][anime]
                            del db['thumb_last_used'][uid][anime]
                            save_db()
                            try:
                                await bot.send_message(uid, font(f"🗑️ **Picture Removed**\n\nYour picture for **\"{anime}\"** was removed — it was not used for 30 days."))
                            except:
                                pass

            await asyncio.sleep(86400)
        except:
            await asyncio.sleep(3600)





async def premium_expiry_monitor():
    while True:
        try:
            if _sf or _rf:
                break

            now = time.time()
            TWO_HOURS = 2 * 60 * 60
            CLEANUP_HOURS = 2 * 60 * 60

            for uid, data in list(db.get('premium_users', {}).items()):
                if is_owner(uid) or is_admin(uid):
                    continue

                expiry = data.get('expires', 0)
                time_left = expiry - now
                time_since_expiry = now - expiry


                if 0 < time_left <= TWO_HOURS and not data.get('notified_2h'):
                    try:
                        hours = int(time_left / 3600)
                        minutes = int((time_left % 3600) / 60)
                        await bot.send_message(uid, font(f"""
⚠️ <b>Your Premium Is About To End!</b>

⏰ Left: {hours}h {minutes}m

<blockquote>⚠️ If you don't renew within 2 hours of it ending, everything of yours will be removed: your followed anime, pictures and settings.</blockquote>

💎 To renew, talk to the owner.
"""), parse_mode=enums.ParseMode.HTML)
                        db['premium_users'][uid]['notified_2h'] = True
                        save_db()
                    except Exception as e:
                        print(f"Failed to send 2h warning to {uid}: {e}")


                elif -300 <= time_since_expiry <= 300 and not data.get('notified_expiry'):
                    try:
                        await bot.send_message(uid, font(f"""
🚫 <b>Your Premium Has Ended!</b>

<blockquote>⚠️ You have 2 HOURS to renew — after that, everything of yours is gone for good.
🎬 Following: {len([d for d in db.get('monitored', {}).values() if any(s['user_id'] == uid for s in d.get('subscribers', []))])} • 🖼️ Pictures: {len(db.get('thumbnails', {}).get(uid, {}))}</blockquote>

💎 To renew, talk to the owner.
"""), parse_mode=enums.ParseMode.HTML)
                        db['premium_users'][uid]['notified_expiry'] = True
                        save_db()
                    except Exception as e:
                        print(f"Failed to send expiry msg to {uid}: {e}")


                elif time_since_expiry >= CLEANUP_HOURS and not data.get('notified_cleanup'):
                    print(f"🗑️ Auto-deleting data for expired user: {uid}")
                    deleted_anime = []
                    deleted_thumbs = []

                    for key, mon_data in list(db.get('monitored', {}).items()):
                        mon_data['subscribers'] = [s for s in mon_data.get('subscribers', []) if s['user_id'] != uid]
                        if not mon_data['subscribers']:
                            deleted_anime.append(mon_data.get('series_name', 'Unknown'))
                            del db['monitored'][key]
                        elif any(s['user_id'] == uid for s in mon_data.get('subscribers', [])):
                            deleted_anime.append(mon_data.get('series_name', 'Unknown'))

                    if uid in db.get('thumbnails', {}):
                        deleted_thumbs = list(db['thumbnails'][uid].keys())
                        del db['thumbnails'][uid]

                    if uid in db.get('thumb_last_used', {}):
                        del db['thumb_last_used'][uid]

                    del db['premium_users'][uid]
                    save_db()

                    try:
                        anime_list = "\n".join([f"   • {name}" for name in deleted_anime]) if deleted_anime else "   • None"
                        thumb_list = "\n".join([f"   • {name}" for name in deleted_thumbs]) if deleted_thumbs else "   • None"
                        await bot.send_message(uid, font(f"""
🗑️ **Your Saved Stuff Is Gone**

2 hours passed since your premium ended, so everything was removed for good.

🎬 **Anime You Followed ({len(deleted_anime)}):**
{anime_list}

🖼️ **Pictures ({len(deleted_thumbs)}):**
{thumb_list}

💎 Get premium again to use the bot: talk to the owner.
"""))
                    except Exception as e:
                        print(f"Failed to send cleanup msg to {uid}: {e}")

            await asyncio.sleep(300)

        except Exception as e:
            print(f"Premium monitor error: {e}")
            traceback.print_exc()
            await asyncio.sleep(300)





async def backup_scheduler():
    while True:
        try:
            if _sf or _rf:
                break

            now = datetime.now()
            next_backup = None
            min_wait = float('inf')

            for bt in BACKUP_TIMES:
                target = now.replace(
                    hour=bt['hour'],
                    minute=bt['minute'],
                    second=0,
                    microsecond=0
                )
                if now >= target:
                    target += timedelta(days=1)

                wait = (target - now).total_seconds()
                if wait < min_wait:
                    min_wait = wait
                    next_backup = target

            if next_backup:
                print(f"⏰ Next backup in {fmt_time(min_wait)}")
                await asyncio.sleep(min_wait)
            else:
                await asyncio.sleep(3600)
                continue

            print("📦 Starting scheduled backup...")
            from bot.utils import create_backup, send_backup_to_channel
            zip_files, stats = await create_backup()

            if zip_files:
                from bot.config import BACKUP_CHANNEL
                if BACKUP_CHANNEL is None:
                    print("✅ Backup saved locally.")
                else:
                    success = await send_backup_to_channel(zip_files, stats)
                    if success:
                        print("✅ Backup sent successfully!")
                        await cleanup_old_backups(bot)
                    else:
                        print("❌ Backup send failed!")
            else:
                print("❌ Backup creation failed!")

            await asyncio.sleep(120)

        except Exception as e:
            print(f"Backup scheduler error: {e}")
            traceback.print_exc()
            await asyncio.sleep(3600)
