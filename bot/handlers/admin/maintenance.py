
import os
import re
import shutil
import sys
import time

from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.config import (
    API_HASH, ARIA2C_BIN, BACKUP_CHANNEL, BASE_DIR, BOT_TOKEN, FFMPEG_BIN, FFPROBE_BIN,
    MAX_BATCH_WORKERS, MAX_DOWNLOAD_WORKERS, MAX_QUEUE, MAX_UPLOAD_PARALLEL,
    SUPPORTED_WEBSITES, TOTAL_WORKERS,
)
from bot.database import active_downloads, db, save_db, task_queue, worker_status
from bot.utils import (
    create_backup, get_system_stats, is_admin, is_owner, send_backup_to_channel,
)
from bot.utils.font import font


@bot.on_message(filters.command("backup"))
async def cmd_backup(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    msg = await m.reply(font("📦 **Saving a backup...**"))

    try:
        zip_files, stats = await create_backup()

        if zip_files:
            if BACKUP_CHANNEL is None:
                await msg.edit(font("✅ **Backup saved!**\n\nIt is in the backups folder."))
            else:
                await msg.edit(font("📤 **Sending it to the channel...**"))
                success = await send_backup_to_channel(zip_files, stats)

                if success:
                    await msg.edit(font("✅ **Backup saved!**\n\nSent to the backup channel."))
                else:
                    await msg.edit(font("❌ **Could not send the backup!**"))
        else:
            await msg.edit(font("❌ **Could not make the backup!**"))
    except Exception as e:
        await msg.edit(font(f"❌ **Something went wrong:** {str(e)[:100]}"))





@bot.on_message(filters.command("log"))
async def cmd_log(c, m):
    # 6 Dec 2026, user asked: /log shows recent bot logs (owner/admin only).
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))

    import html as _html

    log_path = os.path.join(BASE_DIR, "bot.log")
    try:
        if not os.path.isfile(log_path) or os.path.getsize(log_path) == 0:
            return await m.reply(font("📋 **Bot Log**\n\nNothing written yet."))
        # Read only the tail — the log file can be large.
        with open(log_path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 65536), os.SEEK_SET)
            chunk = f.read().decode("utf-8", errors="replace")
        lines = chunk.splitlines()[-25:]
        text = "\n".join(lines).strip()
        if not text:
            return await m.reply(font("📋 **Bot Log**\n\nNothing written yet."))
        if len(text) > 3500:
            text = text[-3500:]
        await m.reply(
            f"<b>{font('Recent bot log')}</b>\n\n<code>{_html.escape(text)}</code>",
            parse_mode=enums.ParseMode.HTML,
        )
    except Exception as e:
        await m.reply(font(f"❌ **Something went wrong:** {str(e)[:100]}"))




@bot.on_message(filters.command("update"))
async def cmd_update(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    await m.reply(font("""📦 **BRING BACK OLD DATA**

━━━━━━━━━━━━━━━━━━━━━━
📤 **Send your backup ZIP files**

Send the backup ZIP files:
• backup_2024-01-15_part1.zip
• backup_2024-01-15_part2.zip
• etc.

━━━━━━━━━━━━━━━━━━━━━━
⚠️ When you have sent them all, send:
`/restore confirm`

━━━━━━━━━━━━━━━━━━━━━━
🔄 Ready!
📤 Send your ZIP files now...
"""))


    if 'restore_mode' not in db:
        db['restore_mode'] = {}

    db['restore_mode'][m.from_user.id] = {
        'active': True,
        'files': [],
        'started': time.time()
    }
    save_db()


@bot.on_message(filters.command("domain"))
async def cmd_domain(c, m):
    uid = m.from_user.id

    if not is_owner(uid):
        return await m.reply(font("Only the owner can use this."))

    args = m.text.split()

    if len(args) < 4 or args[2].lower() != 'to':
        return await m.reply(font("""
🔗 **CHANGE A WEBSITE ADDRESS**
━━━━━━━━━━━━━━━━━━━━━━

📝 **How to use:**
`/domain old_domain to new_domain`

📌 **Try this:**
`/domain toono.in to toono.app`
`/domain raretoonsindia.com to rareanimes.app`
━━━━━━━━━━━━━━━━━━━━━━
"""))

    old_domain = args[1].lower().replace('https://', '').replace('http://', '').strip('/')
    new_domain = args[3].lower().replace('https://', '').replace('http://', '').strip('/')

    msg = await m.reply(font(f"⏳ **Working on it...**\n\n`{old_domain}` → `{new_domain}`"))

    changes = 0
    affected_anime = []

    for key, data in db.get('monitored', {}).items():
        changed = False

        for field in ['series_url', 'monitor_url']:
            if field in data and data[field]:

                new_val = re.sub(re.escape(old_domain), new_domain, data[field], flags=re.IGNORECASE)

                if new_val != data[field]:
                    data[field] = new_val
                    changes += 1
                    changed = True

        if changed:
            affected_anime.append(data.get('series_name', 'Unknown'))


    for site_key, site_data in SUPPORTED_WEBSITES.items():
        new_patterns = []
        pattern_changed = False

        for pattern in site_data['patterns']:
            if old_domain in pattern.lower():
                new_pattern = re.sub(re.escape(old_domain), new_domain, pattern, flags=re.IGNORECASE)
                new_patterns.append(new_pattern)
                pattern_changed = True
            else:
                new_patterns.append(pattern)


        if pattern_changed:
            if new_domain not in new_patterns:
                new_patterns.append(new_domain)
            site_data['patterns'] = new_patterns
            changes += 1

    save_db()

    anime_list = "\n".join([f"   • {name}" for name in affected_anime]) if affected_anime else "   • None"

    await msg.edit(font(f"""
✅ **WEBSITE ADDRESS CHANGED!**
━━━━━━━━━━━━━━━━━━━━━━

🔄 `{old_domain}` → `{new_domain}`

📊 Links changed: **{changes}**

━━━━━━━━━━━━━━━━━━━━━━
📺 **Anime touched by this:**
{anime_list}
━━━━━━━━━━━━━━━━━━━━━━
"""))

@bot.on_message(filters.command("dashboard"))
async def cmd_dashboard(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))

    import platform


    stats = get_system_stats()


    start_ping = time.time()
    try:
        await c.get_me()
        ping_ms = (time.time() - start_ping) * 1000
    except:
        ping_ms = 0


    working = sum(1 for s in worker_status.values() if s == "working")
    idle_count = sum(1 for s in worker_status.values() if s == "idle")


    total_users = len(db.get('users', {}))
    premium_users = len(db.get('premium_users', {}))
    total_admins = len(db.get('admins', set()))
    total_monitored = len(db.get('monitored', {}))
    total_thumbnails = sum(len(t) for t in db.get('thumbnails', {}).values())
    total_captions = len(db.get('captions', {}))
    banned_users = len(db.get('banned', set()))


    queue_size = len(task_queue)
    active_count = len(active_downloads)


    msg = f"""
╔═════════════════╗
║  🎌 **OVERVIEW** ║
╚═════════════════╝

━━━━━━━━━━━━━━━━━━━━━━
📡 **CONNECTION**
━━━━━━━━━━━━━━━━━━━━━━
🏓 Ping: **{ping_ms:.2f} ms**
🐍 Python: **{platform.python_version()}**
"""

    if stats:
        ram_pct = stats['ram_percent']
        disk_pct = stats['disk_percent']
        cpu_pct = stats['cpu_percent']

        msg += f"""
━━━━━━━━━━━━━━━━━━━━━━
💻 **THIS MACHINE**
━━━━━━━━━━━━━━━━━━━━━━
🧠 RAM: {stats['ram_used']:.1f}GB / {stats['ram_total']:.1f}GB ({ram_pct:.1f}%)
💿 Disk: {stats['disk_used']:.1f}GB / {stats['disk_total']:.1f}GB ({disk_pct:.1f}%)
⚡ CPU: {cpu_pct:.1f}%
"""

    msg += f"""
━━━━━━━━━━━━━━━━━━━━━━
👷 **HELPERS AT WORK**
━━━━━━━━━━━━━━━━━━━━━━
📦 In total: **{TOTAL_WORKERS}**
🟢 Messages: **1**
🔵 Downloads: **{MAX_DOWNLOAD_WORKERS}** (Busy: {working}, Free: {idle_count})
📤 Uploads: **{MAX_UPLOAD_PARALLEL}**

━━━━━━━━━━━━━━━━━━━━━━
📊 **WAITING LINE**
━━━━━━━━━━━━━━━━━━━━━━
📋 Waiting: **{queue_size} of {MAX_QUEUE}**
📥 Running now: **{active_count}**

━━━━━━━━━━━━━━━━━━━━━━
👥 **PEOPLE**
━━━━━━━━━━━━━━━━━━━━━━
👤 In total: **{total_users}**
💎 Premium: **{premium_users}**
⚔️ Admins: **{total_admins}**
🚫 Blocked: **{banned_users}**

━━━━━━━━━━━━━━━━━━━━━━
📺 **SAVED STUFF**
━━━━━━━━━━━━━━━━━━━━━━
🎬 Anime being watched: **{total_monitored}**
🖼️ Thumbnails: **{total_thumbnails}**
📝 Captions: **{total_captions}**

━━━━━━━━━━━━━━━━━━━━━━
👑 Owner: `{db['owner_id']}`
━━━━━━━━━━━━━━━━━━━━━━
"""

    await m.reply(font(msg))


def startup_diagnostics():
    print("\n🔎 STARTUP CHECK")
    print(f"🐍 Python: {sys.version.split()[0]}")
    print(f"📁 Base directory: {BASE_DIR}")
    checks = {
        "aria2c": ARIA2C_BIN,
        "ffmpeg": FFMPEG_BIN,
        "ffprobe": FFPROBE_BIN,
    }
    for name, path in checks.items():
        if os.path.isfile(path) or shutil.which(path):
            print(f"✅ {name}: {path}")
        else:
            print(f"⚠️ {name}: not found yet ({path})")
    if not API_HASH or not BOT_TOKEN:
        raise RuntimeError("API_HASH and BOT_TOKEN must be configured in .env or environment variables.")
    print(f"⚙️ Workers: downloads={MAX_DOWNLOAD_WORKERS}, uploads={MAX_UPLOAD_PARALLEL}, batches={MAX_BATCH_WORKERS}")
