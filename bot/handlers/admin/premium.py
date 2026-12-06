
import asyncio
import time

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.utils import add_premium, is_admin, is_owner, remove_premium
from bot.utils.font import font






@bot.on_message(filters.command("pm"))
async def cmd_premium(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    if len(m.command) < 3:
        return await m.reply(font("❌ How to use: `/pm <UserID> <Days>`\n\nTry this: `/pm 123456789 30`"))

    try:
        target_id = int(m.command[1])
        days = int(m.command[2])
    except:
        return await m.reply(font("❌ Wrong way to write it — use numbers only"))

    if days < 1 or days > 3650:
        return await m.reply(font("❌ Days must be between 1 and 3650"))

    add_premium(target_id, days, m.from_user.id)

    from datetime import datetime, timedelta
    expiry_date = datetime.now() + timedelta(days=days)
    expiry_str = expiry_date.strftime("%d %b %Y")

    await m.reply(font(f"""
✅ **Premium turned on!**

━━━━━━━━━━━━━━━━━━━━━━
👤 Person: `{target_id}`
💎 For: {days} days
📅 Expires: {expiry_str}
👮 By: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))

    try:
        await c.send_message(target_id, font(f"""
🎉 **Your premium is on!**

━━━━━━━━━━━━━━━━━━━━━━
💎 You now have premium!

⏳ Good for: {days} days
📅 Expires: {expiry_str}

━━━━━━━━━━━━━━━━━━━━━━
✨ **What you can do now:**
🎬 Auto watch for new episodes
📥 Download many episodes at once
🖼️ Your own thumbnails
⚡ Faster downloads

Send /start to begin
"""))
    except:
        await m.reply(font("⚠️ Could not tell them — they have not started the bot yet"))


@bot.on_message(filters.command(["repm", "pm_remov"]))
async def cmd_remove_premium(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    if len(m.command) < 2:
        return await m.reply(font("❌ How to use: `/pm_remov <UserID>`"))

    try:
        target_id = int(m.command[1])
    except:
        return await m.reply(font("❌ That is not a good ID"))

    if target_id == db['owner_id']:
        return await m.reply(font("❌ You can't take premium from the owner"))

    if target_id in db.get('admins', set()):
        return await m.reply(font("❌ You can't take premium from an admin"))

    if remove_premium(target_id):
        await m.reply(font(f"""
✅ **Premium turned off!**

━━━━━━━━━━━━━━━━━━━━━━
👤 Person: `{target_id}`
🔓 Now: A free user
👮 By: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))

        try:
            await c.send_message(target_id, font("⚠️ **Your premium has ended**\n\nMessage @dr_nginx to get it back"))
        except:
            pass
    else:
        await m.reply(font("❌ This person does not have premium"))

@bot.on_message(filters.command("pmlist"))
async def cmd_premium_list(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    premium_users = db.get('premium_users', {})

    if not premium_users:
        return await m.reply(font("📋 Nobody has premium yet"))

    from datetime import datetime

    msg = "💎 **PEOPLE WITH PREMIUM**\n"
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
        msg += f"   👤 Name: {username}\n"
        msg += f"   ⏳ Days left: {days_left}\n"
        msg += f"   📅 Expires: {expiry_str}\n"
        msg += f"━━━━━━━━━━━━━━━━━━━━━━\n"

    msg += f"\n📊 Total: {len(premium_users)} people"

    await m.reply(font(msg))





async def broadcast_free_access(c, expiry_str):
    success, failed = 0, 0
    broadcast_msg = f"""
🎉 **GOOD NEWS!** 🎉

━━━━━━━━━━━━━━━━━━━━━━
You can now use this bot totally **FREE**!

📅 **Free until:** {expiry_str}
━━━━━━━━━━━━━━━━━━━━━━

Everyone can now use:
🎬 Auto watch for new episodes
📥 Download many episodes at once
🖼️ Your own thumbnails
⚡ Faster downloads

Go grab your favourite anime now! 🚀
"""

    for uid in list(db.get('users', {}).keys()):
        try:
            await c.send_message(uid, font(broadcast_msg))
            success += 1
        except:
            failed += 1
        await asyncio.sleep(0.1)


    try:
        await c.send_message(db['owner_id'], font(f"📢 **Free-access message sent to all!**\n✅ Reached: {success}\n❌ Did not reach: {failed}"))
    except:
        pass


@bot.on_message(filters.command("free"))
async def cmd_free(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    if len(m.command) < 2:
        return await m.reply(font("❌ **How to use:** `/free <days>`\n\n📌 **Try this:** `/free 20` (free for 20 days)"))

    try:
        days = int(m.command[1])
        if days < 1:
            return await m.reply(font("❌ Days must be 1 or more."))
    except:
        return await m.reply(font("❌ **Wrong format!** Please send only a number."))


    expiry_timestamp = time.time() + (days * 86400)
    db['global_free_expiry'] = expiry_timestamp
    save_db()


    from datetime import datetime
    expiry_date = datetime.fromtimestamp(expiry_timestamp)
    expiry_str = expiry_date.strftime("%d %b %Y, %I:%M %p")

    await m.reply(font(f"""
✅ **FREE ACCESS IS ON FOR EVERYONE!**

━━━━━━━━━━━━━━━━━━━━━━
⏳ **For:** {days} days
📅 **Ends on:** {expiry_str}
━━━━━━━━━━━━━━━━━━━━━━

✅ Saved.
📤 Telling all old users about it in the background...
"""))


    asyncio.create_task(broadcast_free_access(c, expiry_str))


@bot.on_message(filters.command("unfree"))
async def cmd_unfree(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    db['global_free_expiry'] = 0
    save_db()

    await m.reply(font("🛑 **FREE ACCESS IS OFF FOR EVERYONE!**\n\nThe bot is back to normal paid mode."))
