
from pyrogram import filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.utils import is_owner
from bot.utils.buttons import danger_btn, kb
from bot.utils.font import font


@bot.on_message(filters.command("admin"))
async def cmd_admin(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    if len(m.command) < 2:
        return await m.reply(font("❌ **How to use:** `/admin <UserID>`\n\n**Try this:** `/admin 123456789`"))

    try:
        t = int(m.command[1])
    except:
        return await m.reply(font("❌ **Wrong ID!**\n\nPlease send a User ID made of numbers only."))

    if t == db['owner_id']:
        return await m.reply(font("❌ **The owner can't be added!**\n\nThe owner can already do everything."))

    if t in db['admins']:
        return await m.reply(font(f"⚠️ **Already an admin!**\n\nUser `{t}` is an admin already."))

    db['admins'].add(t)
    save_db()

    await m.reply(font(f"""✅ **Admin added!**

━━━━━━━━━━━━━━━━━━━━━━
👤 User ID: `{t}`
⚔️ New role: Admin
👮 Added by: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))


    try:
        await c.send_message(t, font(f"""⚔️ **You are an admin now!**

━━━━━━━━━━━━━━━━━━━━━━
You can now use the admin tools.

Send /start to see them.
━━━━━━━━━━━━━━━━━━━━━━
"""))
    except:
        await m.reply(font("⚠️ Could not tell the user — they have not started the bot yet"))

@bot.on_message(filters.command("radmin"))
async def cmd_radmin(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    if len(m.command) < 2:
        return await m.reply(font("❌ **How to use:** `/radmin <UserID>`\n\n**Try this:** `/radmin 123456789`"))

    try:
        t = int(m.command[1])
    except:
        return await m.reply(font("❌ **Wrong ID!**\n\nPlease send a User ID made of numbers only."))

    if t not in db['admins']:
        return await m.reply(font(f"⚠️ **Not an admin!**\n\nUser `{t}` is not on the admin list."))

    db['admins'].discard(t)
    save_db()

    await m.reply(font(f"""✅ **Admin removed!**

━━━━━━━━━━━━━━━━━━━━━━
👤 User ID: `{t}`
🔓 Now: Normal user
Removed by: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))


    try:
        await c.send_message(t, font("⚠️ **Admin access taken away**\n\nYou are no longer an admin."))
    except:
        pass

@bot.on_message(filters.command("seeadmin"))
async def cmd_seeadmin(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))

    if not db['admins']:
        return await m.reply(font("⚔️ **No admins yet**\n\nNobody has been made an admin.\n\nUse `/admin <UserID>` to add one."))

    admin_list = ""
    for i, uid in enumerate(db['admins'], 1):
        try:
            user = await c.get_users(uid)
            name = user.first_name
            username = f"@{user.username}" if user.username else "No username"
        except:
            name = "Unknown"
            username = "N/A"

        admin_list += f"{i}. **{name}**\n   📱 ID: `{uid}`\n   👤 {username}\n\n"

    await m.reply(font(f"""⚔️ **ADMINS**

━━━━━━━━━━━━━━━━━━━━━━
{admin_list}
━━━━━━━━━━━━━━━━━━━━━━
📊 In total: {len(db['admins'])} admins
"""))

@bot.on_message(filters.command("reset"))
async def cmd_reset(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("Only the owner can use this."))
    btns = [[danger_btn(font("⚠️ Yes, delete all"), callback_data="reset_yes")], [danger_btn(font("❌ No, keep it"), callback_data="reset_no")]]
    await m.reply(font("⚠️ **Delete everything?**"), reply_markup=kb(btns))

@bot.on_callback_query(filters.regex(r"^reset_"))
async def cb_reset(c, q):
    if not is_owner(q.from_user.id):
        return await q.answer(font("Only the owner can use this."), show_alert=True)
    if q.data == "reset_no": return await q.message.edit(font("❌ Stopped — nothing changed"))
    o = db['owner_id']
    db.update({'admins': set(), 'banned': set(), 'users': {}, 'monitored': {}, 'thumbnails': {}, 'thumb_last_used': {}, 'owner_id': o})
    save_db()
    await q.message.edit(font("✅ **All cleared!**"))
