
import asyncio
from datetime import datetime

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.utils import is_admin, is_owner, is_premium
from bot.utils.buttons import danger_btn, kb
from bot.utils.font import font


@bot.on_message(filters.command("ban"))
async def cmd_ban(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))
    if len(m.command) < 2: return await m.reply(font("❌ Use it like this: `/ban ID`"))
    try: t = int(m.command[1])
    except: return await m.reply(font("❌ That is not a good ID"))
    if t == db['owner_id']: return await m.reply(font("❌ You can't block the owner"))
    db['banned'].add(t)
    db['admins'].discard(t)
    save_db()
    await m.reply(font(f"🚫 Blocked user: `{t}`"))

@bot.on_message(filters.command("unban"))
async def cmd_unban(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))
    if len(m.command) < 2: return await m.reply(font("❌ Use it like this: `/unban ID`"))
    try: t = int(m.command[1])
    except: return await m.reply(font("❌ That is not a good ID"))
    db['banned'].discard(t)
    save_db()
    await m.reply(font(f"✅ User is back: `{t}`"))

@bot.on_message(filters.command("seeban"))
async def cmd_seeban(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))
    if not db['banned']: return await m.reply(font("🚫 Nobody is blocked"))
    t = "🚫 **Blocked people:**\n" + "\n".join([f"`{u}`" for u in db['banned']])
    await m.reply(font(t))




@bot.on_message(filters.command("npcleanup"))
async def cmd_npcleanup(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))


    non_premium_with_data = set()


    for key, data in db['monitored'].items():
        for sub in data['subscribers']:
            uid = sub['user_id']
            if not is_premium(uid) and not is_admin(uid) and not is_owner(uid):
                non_premium_with_data.add(uid)


    for uid in db.get('thumbnails', {}).keys():
        if not is_premium(uid) and not is_admin(uid) and not is_owner(uid):
            non_premium_with_data.add(uid)

    if not non_premium_with_data:
        return await m.reply(font("✅ **Nothing to clean!**\n\nEveryone who has saved stuff here is a premium user, an admin, or the owner."))


    preview_anime = 0
    preview_thumbs = 0

    for key, data in db['monitored'].items():
        for sub in data['subscribers']:
            if sub['user_id'] in non_premium_with_data:
                preview_anime += 1
                break

    for uid in non_premium_with_data:
        if uid in db.get('thumbnails', {}):
            preview_thumbs += len(db['thumbnails'][uid])

    btns = [
        [danger_btn(font("⚠️ Yes, delete it all"), callback_data="npcleanup_confirm")],
        [danger_btn(font("❌ Cancel"), callback_data="npcleanup_cancel")]
    ]

    await m.reply(font(f"""
⚠️ **CLEAN UP FREE USERS' SAVED STUFF**

━━━━━━━━━━━━━━━━━━━━━━
📊 **Found {len(non_premium_with_data)} free users with saved stuff**

🗑️ **This will delete:**
   🎬 Anime being watched: about {preview_anime}
   🖼️ Thumbnails: about {preview_thumbs}

━━━━━━━━━━━━━━━━━━━━━━
⚠️ You can't undo this!

Are you sure?
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))


@bot.on_callback_query(filters.regex(r"^npcleanup_"))
async def cb_npcleanup(c, q):
    if not is_admin(q.from_user.id):
        return await q.answer(font("Only admins can use this."), show_alert=True)

    if q.data == "npcleanup_cancel":
        return await q.message.edit(font("❌ **Clean-up stopped**"))


    await q.message.edit(font("⏳ **Starting the clean-up...**\n\n📊 Done: 0%"))


    await q.message.edit(font("🔍 **Step 1 of 5:** Finding free users...\n\n📊 Done: [██░░░░░░░░] 20%"))

    removed_data = {}
    non_premium_users = set()

    for uid in db.get('users', {}).keys():
        if not is_premium(uid) and not is_admin(uid) and not is_owner(uid):
            non_premium_users.add(uid)

    for uid in db.get('thumbnails', {}).keys():
        if not is_premium(uid) and not is_admin(uid) and not is_owner(uid):
            non_premium_users.add(uid)

    for key, data in db['monitored'].items():
        for sub in data['subscribers']:
            uid = sub['user_id']
            if not is_premium(uid) and not is_admin(uid) and not is_owner(uid):
                non_premium_users.add(uid)


    await q.message.edit(font(f"🎬 **Step 2 of 5:** Removing watched anime...\n\n👥 Found: {len(non_premium_users)} people\n📊 Done: [████░░░░░░] 40%"))

    for key, data in list(db['monitored'].items()):
        series_name = data.get('series_name', 'Unknown')

        for sub in list(data['subscribers']):
            uid = sub['user_id']
            if uid in non_premium_users:
                if uid not in removed_data:
                    removed_data[uid] = {'anime': [], 'thumbs': [], 'captions': False}

                if series_name not in removed_data[uid]['anime']:
                    removed_data[uid]['anime'].append(series_name)

                data['subscribers'].remove(sub)


        if not data['subscribers']:
            del db['monitored'][key]


    await q.message.edit(font("🖼️ **Step 3 of 5:** Removing thumbnails...\n\n📊 Done: [██████░░░░] 60%"))

    for uid in list(db.get('thumbnails', {}).keys()):
        if uid in non_premium_users:
            if uid not in removed_data:
                removed_data[uid] = {'anime': [], 'thumbs': [], 'captions': False}

            removed_data[uid]['thumbs'] = list(db['thumbnails'][uid].keys())
            del db['thumbnails'][uid]

            if uid in db.get('thumb_last_used', {}):
                del db['thumb_last_used'][uid]


    await q.message.edit(font("📝 **Step 4 of 5:** Removing captions...\n\n📊 Done: [████████░░] 80%"))

    for uid in list(db.get('captions', {}).keys()):
        if uid in non_premium_users:
            if uid not in removed_data:
                removed_data[uid] = {'anime': [], 'thumbs': [], 'captions': False}

            removed_data[uid]['captions'] = True
            del db['captions'][uid]


    for uid in list(db.get('thumb_last_used', {}).keys()):
        if uid in non_premium_users:
            del db['thumb_last_used'][uid]


    await q.message.edit(font(f"💾 **Step 5 of 5:** Saving everything...\n\n📊 Done: [█████████░] 90%"))

    save_db()

    await q.message.edit(font("✅ **Clean-up done!**\n\n📊 Done: [██████████] 100%"))
    await asyncio.sleep(1)


    if not removed_data:
        return await q.message.edit(font("✅ **Nothing to remove!**"))

    total_users = len(removed_data)
    total_anime = sum(len(d['anime']) for d in removed_data.values())
    total_thumbs = sum(len(d['thumbs']) for d in removed_data.values())
    total_captions = sum(1 for d in removed_data.values() if d.get('captions'))


    report_lines = []
    for uid, data in removed_data.items():
        user_section = f"\n👤 **User ID:** `{uid}`"

        if data['anime']:
            user_section += f"\n   🎬 **Anime taken off ({len(data['anime'])}):**"
            for anime in data['anime'][:5]:
                user_section += f"\n      • {anime}"
            if len(data['anime']) > 5:
                user_section += f"\n      • ...+{len(data['anime']) - 5} more"

        if data['thumbs']:
            user_section += f"\n   🖼️ **Thumbnails taken off ({len(data['thumbs'])}):**"
            for thumb in data['thumbs'][:5]:
                user_section += f"\n      • {thumb}"
            if len(data['thumbs']) > 5:
                user_section += f"\n      • ...+{len(data['thumbs']) - 5} more"

        if data.get('captions'):
            user_section += f"\n   📝 **Caption:** Taken off"

        report_lines.append(user_section)


    full_report = f"""
🗑️ **CLEAN-UP DONE!**

━━━━━━━━━━━━━━━━━━━━━━
📊 **WHAT WAS DONE**
━━━━━━━━━━━━━━━━━━━━━━
👥 People cleaned up: **{total_users}**
🎬 Anime removed: **{total_anime}**
🖼️ Thumbnails removed: **{total_thumbs}**
📝 Captions removed: **{total_captions}**

━━━━━━━━━━━━━━━━━━━━━━
📋 **FULL LIST**
━━━━━━━━━━━━━━━━━━━━━━
"""

    for line in report_lines:
        full_report += line + "\n"

    full_report += f"""
━━━━━━━━━━━━━━━━━━━━━━
✅ **Done by:** {q.from_user.first_name}
⏰ **Time:** {datetime.now().strftime('%d %b %Y, %H:%M')}
━━━━━━━━━━━━━━━━━━━━━━
"""


    if len(full_report) > 4000:

        summary = f"""
🗑️ **CLEAN-UP DONE!**

━━━━━━━━━━━━━━━━━━━━━━
📊 **WHAT WAS DONE**
━━━━━━━━━━━━━━━━━━━━━━
👥 People cleaned up: **{total_users}**
🎬 Anime removed: **{total_anime}**
🖼️ Thumbnails removed: **{total_thumbs}**
📝 Captions removed: **{total_captions}**

━━━━━━━━━━━━━━━━━━━━━━
📋 The full list is too long.
Sending it in parts...
━━━━━━━━━━━━━━━━━━━━━━
"""
        await q.message.edit(font(summary))


        current_chunk = "📋 **FULL LIST:**\n"
        for line in report_lines:
            if len(current_chunk) + len(line) > 3500:
                await c.send_message(q.message.chat.id, font(current_chunk))
                current_chunk = ""
            current_chunk += line + "\n━━━━━━━━━━━━━━━━━━━━━━"

        if current_chunk:
            current_chunk += f"\n\n✅ **Done by:** {q.from_user.first_name}"
            await c.send_message(q.message.chat.id, font(current_chunk))
    else:
        await q.message.edit(font(full_report))

    print(f"✅ NPCleanup: {total_users} users, {total_anime} anime, {total_thumbs} thumbs removed")
