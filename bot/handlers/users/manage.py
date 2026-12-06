
from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.config import MAX_INTERVAL, MIN_INTERVAL, SUPPORTED_WEBSITES
from bot.database import db, save_db
from bot.utils import (
    get_premium_days_left, is_admin, is_banned, is_owner, is_premium,
    premium_check, role,
)
from bot.utils.buttons import danger_btn, kb
from bot.utils.font import font


@bot.on_message(filters.command("list"))
async def cmd_list(c, m):
    uid = m.from_user.id
    if not await premium_check(m): return
    us = [d for d in db['monitored'].values() if any(s['user_id'] == uid for s in d['subscribers'])]
    if not us: return await m.reply(font("📺 You are not following any anime yet"))
    t = "📺 **Anime you follow:**\n\n"
    for i, s in enumerate(us, 1):
        t += f"{i}. **{s['series_name']}** (Ep {s['last_episode']})\n"
    await m.reply(font(t))

@bot.on_message(filters.command("del"))
async def cmd_del(c, m):
    uid = m.from_user.id
    if not await premium_check(m): return
    us = [(k, d) for k, d in db['monitored'].items() if any(s['user_id'] == uid for s in d['subscribers'])]
    if not us: return await m.reply(font("📺 Nothing to remove"))
    if len(m.command) < 2: return await m.reply(font("❌ Send it like this: `/del <num>`"))
    try: num = int(m.command[1])
    except: return await m.reply(font("❌ Please send a number"))
    if num < 1 or num > len(us): return await m.reply(font("❌ That number is not on your list"))

    k, d = us[num - 1]
    d['subscribers'] = [x for x in d['subscribers'] if x['user_id'] != uid]
    if not d['subscribers']: del db['monitored'][k]
    save_db()
    await m.reply(font(f"✅ Stopped following: **{d['series_name']}**"))

@bot.on_message(filters.command("website"))
async def cmd_website(c, m):
    uid = m.from_user.id
    if not await premium_check(m):
        return


    user_monitors = []
    for key, data in db['monitored'].items():
        for sub in data['subscribers']:
            if sub['user_id'] == uid:
                user_monitors.append(data)
                break

    if not user_monitors:
        return await m.reply(font(f"""
📺 **You are not following any anime yet**

Start one with `/set URL`
Works with: toono.app, rareanimes.buzz, animedubhindi.me
"""))

    text = """📺 **ANIME YOU FOLLOW**

"""

    for i, data in enumerate(user_monitors, 1):
        site_key = data.get('site_key', 'unknown')
        # /set_monitor creates multi-source entries (site_key 'multi':
        # Toono + RareAnimes + AnimeSalt). SUPPORTED_WEBSITES has no
        # 'multi' key, so it used to show '🔗 Unknown' — cosmetic only,
        # monitoring worked fine.
        if site_key == 'multi':
            site_name = '🔀 Multi (Toono + RareAnimes + AnimeSalt)'
        else:
            site_data = SUPPORTED_WEBSITES.get(site_key, {'name': '🔗 Unknown'})
            site_name = site_data['name']

        title = data.get('series_name', 'Unknown')
        season = data.get('last_season', 1)
        episode = data.get('last_episode', 0)
        monitor_url = data.get('monitor_url', data.get('series_url', 'N/A'))

        text += f"""**{i}. {title}**
   {site_name} • S{season} Ep {episode}
   🔗 `{monitor_url[:50]}...`

"""

    text += f"""📊 **Total:** {len(user_monitors)} anime
/list - See your list • /del NUM - Stop following one • /time MINS - How often I check
"""

    await m.reply(font(text))

@bot.on_message(filters.command("time"))
async def cmd_time(c, m):
    uid = m.from_user.id
    if len(m.command) < 2:
        cur = db['users'].get(uid, {}).get('interval', 3)
        return await m.reply(font(f"⏰ Right now: every {cur} min"))
    if not await premium_check(m): return
    try: mins = int(m.command[1])
    except: return await m.reply(font("❌ Please send a number"))
    if mins < MIN_INTERVAL or mins > MAX_INTERVAL: return await m.reply(font(f"❌ Pick between {MIN_INTERVAL} and {MAX_INTERVAL}"))

    if uid not in db['users']: db['users'][uid] = {}
    db['users'][uid]['interval'] = mins
    for k, d in db['monitored'].items():
        if any(s['user_id'] == uid for s in d['subscribers']):
            db['monitored'][k]['interval'] = mins
    save_db()
    await m.reply(font(f"✅ I will check every {mins} min now"))

@bot.on_message(filters.command("cleanup"))
async def cmd_cleanup_user(c, m):
    uid = m.from_user.id

    if is_banned(uid):
        return await m.reply(font("🚫 You can't use this bot"))


    btns = [
        [danger_btn(font("⚠️ Yes, Reset"), callback_data=f"cleanup_confirm_{uid}")],
        [danger_btn(font("❌ Cancel"), callback_data="cleanup_cancel")]
    ]


    monitored_count = len([d for d in db['monitored'].values() if any(s['user_id'] == uid for s in d['subscribers'])])
    thumb_count = len(db.get('thumbnails', {}).get(uid, {}))
    has_caption = uid in db.get('captions', {})
    channel_count = len(db.get('channels', {}).get(uid, []))
    has_metadata = uid in db.get('metadata', {})
    rename_count = len(db.get('rename_rules', {}).get(uid, []))

    await m.reply(font(f"""
⚠️ <b>Delete all your data?</b>

🎬 Anime you follow: <b>{monitored_count}</b>
🖼️ Thumbnails: <b>{thumb_count}</b>
📝 Caption: <b>{'Yes' if has_caption else 'No'}</b>
📢 Channels: <b>{channel_count}</b>
🏷️ Metadata: <b>{'Yes' if has_metadata else 'No'}</b>
✏️ Rename rules: <b>{rename_count}</b>

<blockquote>⚠️ You cannot get this back. Your premium stays safe.</blockquote>
"""), parse_mode=enums.ParseMode.HTML, reply_markup=kb(btns))


@bot.on_callback_query(filters.regex(r"^cleanup_"))
async def cb_cleanup(c, q):
    uid = q.from_user.id
    data = q.data

    if data == "cleanup_cancel":
        return await q.message.edit(font("❌ **Okay, nothing deleted**"))

    if data.startswith("cleanup_confirm_"):
        target_uid = int(data.split("_")[2])


        if uid != target_uid and not is_owner(uid):
            return await q.answer(font("❌ You can only delete your own data!"), show_alert=True)

        await q.message.edit(font("⏳ **Deleting your data...**"))

        removed = {
            'anime': 0,
            'thumbs': 0,
            'caption': False,
            'channels': 0,
            'metadata': False,
            'rename': 0
        }


        for key, data in list(db['monitored'].items()):
            data['subscribers'] = [s for s in data['subscribers'] if s['user_id'] != target_uid]
            if not data['subscribers']:
                removed['anime'] += 1
                del db['monitored'][key]
            elif any(s['user_id'] == target_uid for s in data.get('subscribers', [])):
                removed['anime'] += 1


        if target_uid in db.get('thumbnails', {}):
            removed['thumbs'] = len(db['thumbnails'][target_uid])
            del db['thumbnails'][target_uid]

        if target_uid in db.get('thumb_last_used', {}):
            del db['thumb_last_used'][target_uid]


        if target_uid in db.get('captions', {}):
            removed['caption'] = True
            del db['captions'][target_uid]


        if target_uid in db.get('channels', {}):
            removed['channels'] = len(db['channels'][target_uid])
            del db['channels'][target_uid]


        if target_uid in db.get('metadata', {}):
            removed['metadata'] = True
            del db['metadata'][target_uid]


        if target_uid in db.get('rename_rules', {}):
            removed['rename'] = len(db['rename_rules'][target_uid])
            del db['rename_rules'][target_uid]

        save_db()

        await q.message.edit(font(f"""
✅ **All your data is deleted!**

🎬 Anime you followed: **{removed['anime']}**
🖼️ Thumbnails: **{removed['thumbs']}**
📝 Caption: **{'Removed' if removed['caption'] else 'N/A'}**
📢 Channels: **{removed['channels']}**
🏷️ Metadata: **{'Removed' if removed['metadata'] else 'N/A'}**
✏️ Rename rules: **{removed['rename']}**

💎 Your premium is still there.
"""))

@bot.on_message(filters.command("status"))
async def cmd_status(c, m):
    uid = m.from_user.id
    sc = len([d for d in db['monitored'].values() if any(s['user_id'] == uid for s in d['subscribers'])])
    tc = len(db['thumbnails'].get(uid, {}))


    if is_owner(uid):
        premium_info = "👑 Owner (Lifetime)"
    elif is_admin(uid):
        premium_info = "⚔️ Admin (Lifetime)"
    elif is_premium(uid):
        days = get_premium_days_left(uid)
        premium_info = f"💎 Premium ({days} days)"
    else:
        premium_info = "🆓 Free User"

    await m.reply(font(f"""
📊 **ABOUT YOU**

👤 {role(uid)}
💎 {premium_info}
📺 Following: {sc} • 🖼️ Thumbnails: {tc}
"""))
