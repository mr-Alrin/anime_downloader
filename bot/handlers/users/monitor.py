
import re
import traceback

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import Task, add_to_queue, db, save_db
from bot.services.scrapers import AnimeDubHindiFinder, Finder, RareAnimesFinder
from bot.utils.status import Status
from bot.utils import (
    cooldown_check, detect_website, is_banned, premium_check, update_cooldown,
)
from bot.utils.font import font


@bot.on_message(filters.command("set"))
async def cmd_set(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("🚫 You can't use this bot"))
    if not await premium_check(m):
        return
    if not await cooldown_check(m):
        return
    if len(m.command) < 2:
        return await m.reply(font("❌ **Send it like this:** `/set URL`"))

    url = m.command[1]


    site_key, site_data = detect_website(url)

    if not site_key:
        return await m.reply(font(f"""
❌ **I do not know this website**

I work with: toono.app, rareanimes.buzz, animedubhindi.me
"""))

    update_cooldown(uid)
    st = Status(c, m.chat.id)
    msg = await st.create(font(f"{site_data['name']} **found!**\n\n⏳ Setting it up..."))

    try:
        title = None
        latest_ep = None
        season = 1
        monitor_url = None
        episode_url = None
        episode_data = None




        if site_key == 'animedubhindi':
            finder = AnimeDubHindiFinder(st)
            result = await finder.get_info(url)

            title = result[0] if len(result) > 0 else None
            season = result[1] if len(result) > 1 else 1
            latest_ep = result[2] if len(result) > 2 else None
            redirect_url = result[3] if len(result) > 3 else None
            episodes = result[4] if len(result) > 4 else {}

            if not title:
                return await msg.edit(font("❌ **I could not read this anime's page**"))

            if not redirect_url:
                return await msg.edit(font("❌ **I could not find its episode page**"))


            monitor_url = redirect_url

            if episodes and latest_ep and latest_ep in episodes:
                episode_data = episodes[latest_ep]




        elif site_key == 'rareanimes':
            await msg.edit(font(f"""
🎭 **RareAnimes**

🔍 Looking for episodes...
"""))

            finder = RareAnimesFinder(st)
            result = await finder.get_info(url)


            title = result[0] if len(result) > 0 else None
            season = result[1] if len(result) > 1 else 1
            latest_ep = result[2] if len(result) > 2 else None
            eps = result[3] if len(result) > 3 else []

            if not title:
                return await msg.edit(font("❌ **I could not read this anime's page**"))

            if not eps:
                return await msg.edit(font("❌ **No episodes here!**"))


            monitor_url = url


            episode_url = None
            for item in eps:
                if isinstance(item, tuple) and len(item) >= 3:
                    s, e, u = item[0], item[1], item[2]
                    if e == latest_ep:
                        episode_url = u
                        break


            if not episode_url and eps:
                last = eps[-1]
                if isinstance(last, tuple) and len(last) >= 3:
                    episode_url = last[2]
                    latest_ep = last[1]




        elif site_key == 'toono':
            if "/series/" not in url:
                return await m.reply(font("❌ **That Toono link is not right**\n\nUse: `/set https://toono.in/series/anime-name`"))

            f = Finder(st)
            title, season, latest_ep, eps = await f.get_info(url)

            if not title:
                return await msg.edit(font("❌ **I could not read this anime's page**"))

            if not eps:
                return await msg.edit(font("❌ **No episodes here!**"))


            monitor_url = url


            for s, e, u in eps:
                if s == season and e == latest_ep:
                    episode_url = u
                    break

            if not episode_url and eps:
                episode_url = eps[-1][2]
                season = eps[-1][0]
                latest_ep = eps[-1][1]

        else:
            return await msg.edit(font("❌ **I cannot follow this kind of link**"))




        key = f"{site_key}_{re.sub(r'[^a-z0-9]', '', title.lower())}"

        for k, d in db['monitored'].items():
            if k == key:
                for sub in d['subscribers']:
                    if sub['user_id'] == uid:
                        if d.get('paused'):
                            d['paused'] = False
                            save_db()
                            return await msg.edit(font(f"✅ **Watching again:** {title}"))
                        return await msg.edit(font(f"⚠️ **You already follow:** {title}"))




        intv = db['users'].get(uid, {}).get('interval', 3)

        if key in db['monitored']:

            if not any(s['user_id'] == uid for s in db['monitored'][key]['subscribers']):
                db['monitored'][key]['subscribers'].append({'user_id': uid, 'chat_id': m.chat.id})
            if db['monitored'][key].get('paused'):
                db['monitored'][key]['paused'] = False
            save_db()
            return await msg.edit(font(f"✅ **Added you to:** {title}"))

        db['monitored'][key] = {
            'series_name': title,
            'series_url': url,
            'monitor_url': monitor_url,
            'site_key': site_key,
            'last_episode': latest_ep or 0,
            'last_season': season or 1,
            'interval': intv,
            'last_check': 0,
            'subscribers': [{'user_id': uid, 'chat_id': m.chat.id}]
        }
        save_db()

        await msg.edit(font(f"""
✅ **I will watch it for you!**

{site_data['name']}
🎬 **{title}**
🏝️ Season {season or 1} • Newest Ep {latest_ep or 0} • I check every {intv} min

📥 Getting the newest episode now...
"""))


        if episode_url or episode_data:
            task = Task(uid, m.chat.id, "episode", f"{key}_ep{latest_ep}", episode_url or url)
            task.series_name = title
            task.episode = latest_ep

            if episode_data:
                task.episode_data = episode_data

            add_to_queue('single', task, st)

    except Exception as e:
        print(f"Set Error: {e}")
        traceback.print_exc()
        await msg.edit(font(f"❌ **Something went wrong:** {str(e)[:100]}"))
