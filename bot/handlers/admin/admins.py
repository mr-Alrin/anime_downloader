
from pyrogram import filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.utils import is_owner
from bot.utils.buttons import danger_btn, kb
from bot.utils.font import font


@bot.on_message(filters.command("admin"))
async def cmd_admin(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("❌ **Owner Only!**\n\nThis command is restricted to bot owner."))

    if len(m.command) < 2:
        return await m.reply(font("❌ **Usage:** `/admin <UserID>`\n\n**Example:** `/admin 123456789`"))

    try:
        t = int(m.command[1])
    except:
        return await m.reply(font("❌ **Invalid ID!**\n\nPlease provide a valid numeric User ID."))

    if t == db['owner_id']:
        return await m.reply(font("❌ **Cannot add owner as admin!**\n\nOwner already has all permissions."))

    if t in db['admins']:
        return await m.reply(font(f"⚠️ **Already Admin!**\n\nUser `{t}` is already an admin."))

    db['admins'].add(t)
    save_db()

    await m.reply(font(f"""✅ **Admin Added!**

━━━━━━━━━━━━━━━━━━━━━━
👤 User ID: `{t}`
⚔️ Role: Admin
👮 Added by: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))


    try:
        await c.send_message(t, font(f"""⚔️ **Admin Access Granted!**

━━━━━━━━━━━━━━━━━━━━━━
You are now an admin of this bot.

Use /start to see admin commands.
━━━━━━━━━━━━━━━━━━━━━━
"""))
    except:
        await m.reply(font("⚠️ Could not notify user (user hasn't started bot)"))

@bot.on_message(filters.command("radmin"))
async def cmd_radmin(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("❌ **Owner Only!**\n\nThis command is restricted to bot owner."))

    if len(m.command) < 2:
        return await m.reply(font("❌ **Usage:** `/radmin <UserID>`\n\n**Example:** `/radmin 123456789`"))

    try:
        t = int(m.command[1])
    except:
        return await m.reply(font("❌ **Invalid ID!**\n\nPlease provide a valid numeric User ID."))

    if t not in db['admins']:
        return await m.reply(font(f"⚠️ **Not an Admin!**\n\nUser `{t}` is not in admin list."))

    db['admins'].discard(t)
    save_db()

    await m.reply(font(f"""✅ **Admin Removed!**

━━━━━━━━━━━━━━━━━━━━━━
👤 User ID: `{t}`
🔓 Role: User (demoted)
?? Removed by: {m.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))


    try:
        await c.send_message(t, font("⚠️ **Admin Access Revoked**\n\nYour admin privileges have been removed."))
    except:
        pass

@bot.on_message(filters.command("seeadmin"))
async def cmd_seeadmin(c, m):
    if not is_owner(m.from_user.id):
        return await m.reply(font("❌ **Owner Only!**\n\nThis command is restricted to bot owner."))

    if not db['admins']:
        return await m.reply(font("⚔️ **No Admins**\n\nNo admins added yet.\n\nUse `/admin <UserID>` to add."))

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

    await m.reply(font(f"""⚔️ **ADMIN LIST**

━━━━━━━━━━━━━━━━━━━━━━
{admin_list}
━━━━━━━━━━━━━━━━━━━━━━
📊 Total: {len(db['admins'])} admins
"""))

@bot.on_message(filters.command("reset"))
async def cmd_reset(c, m):
    if not is_owner(m.from_user.id): return
    btns = [[danger_btn(font("⚠️ YES"), callback_data="reset_yes")], [danger_btn(font("❌ No"), callback_data="reset_no")]]
    await m.reply(font("⚠️ **Reset ALL?**"), reply_markup=kb(btns))

@bot.on_callback_query(filters.regex(r"^reset_"))
async def cb_reset(c, q):
    if not is_owner(q.from_user.id): return
    if q.data == "reset_no": return await q.message.edit(font("❌ Cancelled"))
    o = db['owner_id']
    db.update({'admins': set(), 'banned': set(), 'users': {}, 'monitored': {}, 'thumbnails': {}, 'thumb_last_used': {}, 'owner_id': o})
    save_db()
    await q.message.edit(font("✅ **Reset!**"))
