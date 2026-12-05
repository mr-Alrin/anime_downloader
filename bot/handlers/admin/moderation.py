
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
    if not is_admin(m.from_user.id): return
    if len(m.command) < 2: return await m.reply(font("❌ `/ban ID`"))
    try: t = int(m.command[1])
    except: return await m.reply(font("❌ Invalid"))
    if t == db['owner_id']: return await m.reply(font("❌ Can't ban owner"))
    db['banned'].add(t)
    db['admins'].discard(t)
    save_db()
    await m.reply(font(f"🚫 Banned: `{t}`"))

@bot.on_message(filters.command("unban"))
async def cmd_unban(c, m):
    if not is_admin(m.from_user.id): return
    if len(m.command) < 2: return await m.reply(font("❌ `/unban ID`"))
    try: t = int(m.command[1])
    except: return await m.reply(font("❌ Invalid"))
    db['banned'].discard(t)
    save_db()
    await m.reply(font(f"✅ Unbanned: `{t}`"))

@bot.on_message(filters.command("seeban"))
async def cmd_seeban(c, m):
    if not is_admin(m.from_user.id): return
    if not db['banned']: return await m.reply(font("🚫 None"))
    t = "🚫 **Banned:**\n" + "\n".join([f"`{u}`" for u in db['banned']])
    await m.reply(font(t))




@bot.on_message(filters.command("npcleanup"))
async def cmd_npcleanup(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("❌ Admin only"))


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
        return await m.reply(font("✅ **No non-premium user data found!**\n\nAll users with data are premium/admin/owner."))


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
        [danger_btn(font("⚠️ YES, REMOVE ALL"), callback_data="npcleanup_confirm")],
        [danger_btn(font("❌ Cancel"), callback_data="npcleanup_cancel")]
    ]

    await m.reply(font(f"""
⚠️ **NON-PREMIUM CLEANUP**

━━━━━━━━━━━━━━━━━━━━━━
📊 **Found {len(non_premium_with_data)} non-premium users with data**

🗑️ **Will be removed:**
   🎬 Monitored Anime: ~{preview_anime}
   🖼️ Thumbnails: ~{preview_thumbs}

━━━━━━━━━━━━━━━━━━━━━━
⚠️ This action is **IRREVERSIBLE**!

Are you sure?
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))


@bot.on_callback_query(filters.regex(r"^npcleanup_"))
async def cb_npcleanup(c, q):
    if not is_admin(q.from_user.id):
        return await q.answer(font("❌ Admin only"), show_alert=True)

    if q.data == "npcleanup_cancel":
        return await q.message.edit(font("❌ **Cleanup Cancelled**"))


    await q.message.edit(font("⏳ **Starting Cleanup...**\n\n📊 Progress: 0%"))


    await q.message.edit(font("🔍 **Step 1/5:** Finding non-premium users...\n\n📊 Progress: [██░░░░░░░░] 20%"))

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


    await q.message.edit(font(f"🎬 **Step 2/5:** Removing anime subscriptions...\n\n👥 Found: {len(non_premium_users)} users\n📊 Progress: [████░░░░░░] 40%"))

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


    await q.message.edit(font("🖼️ **Step 3/5:** Removing thumbnails...\n\n📊 Progress: [██████░░░░] 60%"))

    for uid in list(db.get('thumbnails', {}).keys()):
        if uid in non_premium_users:
            if uid not in removed_data:
                removed_data[uid] = {'anime': [], 'thumbs': [], 'captions': False}

            removed_data[uid]['thumbs'] = list(db['thumbnails'][uid].keys())
            del db['thumbnails'][uid]

            if uid in db.get('thumb_last_used', {}):
                del db['thumb_last_used'][uid]


    await q.message.edit(font("📝 **Step 4/5:** Removing captions...\n\n📊 Progress: [████████░░] 80%"))

    for uid in list(db.get('captions', {}).keys()):
        if uid in non_premium_users:
            if uid not in removed_data:
                removed_data[uid] = {'anime': [], 'thumbs': [], 'captions': False}

            removed_data[uid]['captions'] = True
            del db['captions'][uid]


    for uid in list(db.get('thumb_last_used', {}).keys()):
        if uid in non_premium_users:
            del db['thumb_last_used'][uid]


    await q.message.edit(font(f"💾 **Step 5/5:** Saving database...\n\n📊 Progress: [█████████░] 90%"))

    save_db()

    await q.message.edit(font("✅ **Cleanup Complete!**\n\n📊 Progress: [██████████] 100%"))
    await asyncio.sleep(1)


    if not removed_data:
        return await q.message.edit(font("✅ **No data to remove!**"))

    total_users = len(removed_data)
    total_anime = sum(len(d['anime']) for d in removed_data.values())
    total_thumbs = sum(len(d['thumbs']) for d in removed_data.values())
    total_captions = sum(1 for d in removed_data.values() if d.get('captions'))


    report_lines = []
    for uid, data in removed_data.items():
        user_section = f"\n👤 **User ID:** `{uid}`"

        if data['anime']:
            user_section += f"\n   🎬 **Anime Removed ({len(data['anime'])}):**"
            for anime in data['anime'][:5]:
                user_section += f"\n      • {anime}"
            if len(data['anime']) > 5:
                user_section += f"\n      • ...+{len(data['anime']) - 5} more"

        if data['thumbs']:
            user_section += f"\n   🖼️ **Thumbnails Removed ({len(data['thumbs'])}):**"
            for thumb in data['thumbs'][:5]:
                user_section += f"\n      • {thumb}"
            if len(data['thumbs']) > 5:
                user_section += f"\n      • ...+{len(data['thumbs']) - 5} more"

        if data.get('captions'):
            user_section += f"\n   📝 **Caption:** Removed"

        report_lines.append(user_section)


    full_report = f"""
🗑️ **NON-PREMIUM CLEANUP COMPLETE!**

━━━━━━━━━━━━━━━━━━━━━━
📊 **SUMMARY**
━━━━━━━━━━━━━━━━━━━━━━
👥 Users Cleaned: **{total_users}**
🎬 Anime Removed: **{total_anime}**
🖼️ Thumbnails Removed: **{total_thumbs}**
📝 Captions Removed: **{total_captions}**

━━━━━━━━━━━━━━━━━━━━━━
📋 **DETAILED REPORT**
━━━━━━━━━━━━━━━━━━━━━━
"""

    for line in report_lines:
        full_report += line + "\n"

    full_report += f"""
━━━━━━━━━━━━━━━━━━━━━━
✅ **Cleanup completed by:** {q.from_user.first_name}
⏰ **Time:** {datetime.now().strftime('%d %b %Y, %H:%M')}
━━━━━━━━━━━━━━━━━━━━━━
"""


    if len(full_report) > 4000:

        summary = f"""
🗑️ **NON-PREMIUM CLEANUP COMPLETE!**

━━━━━━━━━━━━━━━━━━━━━━
📊 **SUMMARY**
━━━━━━━━━━━━━━━━━━━━━━
👥 Users Cleaned: **{total_users}**
🎬 Anime Removed: **{total_anime}**
🖼️ Thumbnails Removed: **{total_thumbs}**
📝 Captions Removed: **{total_captions}**

━━━━━━━━━━━━━━━━━━━━━━
📋 Detailed report is too long.
Sending as separate messages...
━━━━━━━━━━━━━━━━━━━━━━
"""
        await q.message.edit(font(summary))


        current_chunk = "📋 **DETAILED REPORT:**\n"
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
