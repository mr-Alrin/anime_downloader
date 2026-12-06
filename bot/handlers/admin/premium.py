
import asyncio
import time

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.utils import add_premium, is_admin, is_owner, remove_premium
from bot.utils.font import font






@bot.on_message(filters.command("pm"))
async def cmd_premium(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("❌ Admin only"))

    if len(m.command) < 3:
        return await m.reply(font("❌ Usage: `/pm <UserID> <Days>`\n\nExample: `/pm 123456789 30`"))

    try:
        target_id = int(m.command[1])
        days = int(m.command[2])
    except:
        return await m.reply(font("❌ Invalid format"))

    if days < 1 or days > 3650:
        return await m.reply(font("❌ Days: 1-3650"))

    add_premium(target_id, days, m.from_user.id)

    from datetime import datetime, timedelta
    expiry_date = datetime.now() + timedelta(days=days)
    expiry_str = expiry_date.strftime("%d %b %Y")

    await m.reply(font(f"""
✅ **Premium Granted!**

━━━━━━━━━━━━━━━━━━━━━━
👤 User: `{target_id}`
💎 Duration: {days} days
📅 Expires: {expiry_str}
👮 By: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))

    try:
        await c.send_message(target_id, font(f"""
🎉 **Premium Activated!**

━━━━━━━━━━━━━━━━━━━━━━
💎 Premium Access Granted!

⏳ Validity: {days} days
📅 Expires: {expiry_str}

━━━━━━━━━━━━━━━━━━━━━━
✨ **Features Unlocked:**
🎬 Auto monitoring
📥 Batch downloads
🖼️ Custom thumbnails
⚡ Fast downloads

Use: /start
"""))
    except:
        await m.reply(font("⚠️ User hasn't started bot"))


@bot.on_message(filters.command(["repm", "pm_remov"]))
async def cmd_remove_premium(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("❌ Admin only"))

    if len(m.command) < 2:
        return await m.reply(font("❌ Usage: `/pm_remov <UserID>`"))

    try:
        target_id = int(m.command[1])
    except:
        return await m.reply(font("❌ Invalid ID"))

    if target_id == db['owner_id']:
        return await m.reply(font("❌ Can't remove owner"))

    if target_id in db.get('admins', set()):
        return await m.reply(font("❌ Can't remove admin"))

    if remove_premium(target_id):
        await m.reply(font(f"""
✅ **Premium Removed!**

━━━━━━━━━━━━━━━━━━━━━━
👤 User: `{target_id}`
🔓 Now: Free User
👮 By: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))

        try:
            await c.send_message(target_id, font("⚠️ **Premium Expired**\n\nContact @RJGamer07 to renew"))
        except:
            pass
    else:
        await m.reply(font("❌ User not premium"))

@bot.on_message(filters.command("pmlist"))
async def cmd_premium_list(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("❌ Admin only"))

    premium_users = db.get('premium_users', {})

    if not premium_users:
        return await m.reply(font("📋 No premium users"))

    from datetime import datetime

    msg = "💎 **PREMIUM USERS**\n"
    msg += "━━━━━━━━━━━━━━━━━━━━━━\n\n"

    sorted_users = sorted(premium_users.items(), key=lambda x: x[1]['expires'])

    for idx, (uid, data) in enumerate(sorted_users, 1):
        try:
            user = await c.get_users(uid)
            name = user.first_name
            username = f"@{user.username}" if user.username else "No username"
        except:
            name = "Unknown"
            username = "N/A"

        expiry_timestamp = data['expires']
        expiry_date = datetime.fromtimestamp(expiry_timestamp)
        expiry_str = expiry_date.strftime("%d %b %Y")

        days_left = int((expiry_timestamp - time.time()) / 86400)

        msg += f"**{idx}.** {name}\n"
        msg += f"   📱 ID: `{uid}`\n"
        msg += f"   👤 User: {username}\n"
        msg += f"   ⏳ Validity: {days_left} days\n"
        msg += f"   📅 Expires: {expiry_str}\n"
        msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"

    msg += f"\n📊 Total: {len(premium_users)} users"

    await m.reply(font(msg))





async def broadcast_free_access(c, expiry_str):
    success, failed = 0, 0
    broadcast_msg = f"""
🎉 **GREAT NEWS!** 🎉

━━━━━━━━━━━━━━━━━━━━━━
Ab aap is bot ko bilkul **FREE** mein use kar sakte hain!

📅 **Free Access Expiry:** {expiry_str}
━━━━━━━━━━━━━━━━━━━━━━

Premium features unlocked for everyone:
🎬 Auto monitoring
📥 Batch downloads
🖼️ Custom thumbnails
⚡ Fast downloads

Jaldi se apne favorite anime download karein! 🚀
"""

    for uid in list(db.get('users', {}).keys()):
        try:
            await c.send_message(uid, font(broadcast_msg))
            success += 1
        except:
            failed += 1
        await asyncio.sleep(0.1)


    try:
        await c.send_message(db['owner_id'], font(f"📢 **Free Access Broadcast Complete!**\n✅ Sent: {success}\n❌ Failed/Blocked: {failed}"))
    except:
        pass


@bot.on_message(filters.command("free"))
async def cmd_free(c, m):
    if not is_admin(m.from_user.id) and not is_owner(m.from_user.id):
        return await m.reply(font("❌ **Admin only command**"))

    if len(m.command) < 2:
        return await m.reply(font("❌ **Usage:** `/free <days>`\n\n📌 **Example:** `/free 20` (20 din ke liye free)"))

    try:
        days = int(m.command[1])
        if days < 1:
            return await m.reply(font("❌ Din 1 ya usse zyada hone chahiye."))
    except:
        return await m.reply(font("❌ **Invalid format!** Sirf number likhein."))


    expiry_timestamp = time.time() + (days * 86400)
    db['global_free_expiry'] = expiry_timestamp
    save_db()


    from datetime import datetime
    expiry_date = datetime.fromtimestamp(expiry_timestamp)
    expiry_str = expiry_date.strftime("%d %b %Y, %I:%M %p")

    await m.reply(font(f"""
✅ **GLOBAL FREE ACCESS ACTIVATED!**

━━━━━━━━━━━━━━━━━━━━━━
⏳ **Duration:** {days} Days
📅 **Exact Expiry:** {expiry_str}
━━━━━━━━━━━━━━━━━━━━━━

✅ Database updated.
📤 Old users ko background mein broadcast start ho gaya hai...
"""))


    asyncio.create_task(broadcast_free_access(c, expiry_str))


@bot.on_message(filters.command("unfree"))
async def cmd_unfree(c, m):
    if not is_admin(m.from_user.id) and not is_owner(m.from_user.id):
        return await m.reply(font("❌ **Admin only command**"))

    db['global_free_expiry'] = 0
    save_db()

    await m.reply(font("🛑 **GLOBAL FREE ACCESS DEACTIVATED!**\n\nBot ab wapas normal/paid mode mein aa gaya hai."))
