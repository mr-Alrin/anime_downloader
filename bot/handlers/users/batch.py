
import re
import traceback

from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.config import MAX_BATCH, SUPPORTED_WEBSITES
from bot.database import Task, add_to_queue
from bot.services.scrapers import AnimeDubHindiFinder, Finder, RareAnimesFinder
from bot.utils.status import Status
from bot.utils import (
    cooldown_check, detect_website, is_banned, premium_check, update_cooldown,
)
from bot.utils.font import font


@bot.on_message(filters.command("batch"))
async def cmd_batch(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("You are banned."))
    if not await premium_check(m):
        return
    if not await cooldown_check(m):
        return

    if len(m.command) < 3:
        return await m.reply(font(f"""
<b>How to use batch</b>
<code>/batch URL S01 Ep 1-5</code> or <code>/batch URL 1-5</code>

Toono: <code>/batch https://toono.app/series/anime S01 Ep 1-10</code>
RareAnimes: <code>/batch https://rareanimes.buzz/anime-name/ 3-8</code>
AnimeDubHindi: <code>/batch https://animedubhindi.me/anime/ Ep 1-5</code>

<blockquote>You can add up to {MAX_BATCH} episodes in one batch.</blockquote>
"""), parse_mode=enums.ParseMode.HTML)

    url = m.command[1]


    site_key, site_data = detect_website(url)

    if not site_key:

        url_lower = url.lower()
        if "rareanimes" in url_lower or "raretoons" in url_lower:
            site_key = 'rareanimes'
            site_data = SUPPORTED_WEBSITES.get('rareanimes', {'name': 'RareAnimes'})
        elif "animedubhindi" in url_lower:
            site_key = 'animedubhindi'
            site_data = SUPPORTED_WEBSITES.get('animedubhindi', {'name': 'AnimeDubHindi'})
        elif "toono" in url_lower:
            site_key = 'toono'
            site_data = SUPPORTED_WEBSITES.get('toono', {'name': 'Toono'})
        else:
            return await m.reply(font(f"""
**This site is not supported**

You can use: toono.app, rareanimes.buzz, animedubhindi.me
"""))


    full_args = " ".join(m.command[2:])

    season_num = None
    start_ep = None
    end_ep = None


    season_match = re.search(r'[Ss](\d+)|[Ss]eason\s*(\d+)', full_args)
    if season_match:
        season_num = int(season_match.group(1) or season_match.group(2))


    ep_match = re.search(r'(?:[Ee]p\s*)?(\d+)\s*(?:-|to)\s*(\d+)', full_args, re.I)
    if ep_match:
        start_ep = int(ep_match.group(1))
        end_ep = int(ep_match.group(2))
        if end_ep < start_ep:
            start_ep, end_ep = end_ep, start_ep
    else:

        try:
            parts = m.command[2].replace(" ", "").split("-")
            if len(parts) == 2:
                start_ep = int(parts[0])
                end_ep = int(parts[1])
                if end_ep < start_ep:
                    start_ep, end_ep = end_ep, start_ep
        except:
            pass

    if start_ep is None or end_ep is None:
        return await m.reply(font(f"""
**That episode range is not right**

Please use: `1-5`, `Ep 1-5` or `S01 Ep 1-5`
"""))

    total_requested = end_ep - start_ep + 1
    if total_requested > MAX_BATCH:
        return await m.reply(font(f"**You can add up to {MAX_BATCH} episodes at a time.**\n\nYou asked for: {total_requested}"))

    update_cooldown(uid)
    st = Status(c, m.chat.id)

    site_name = site_data.get('name', 'Unknown')
    msg = await st.create(font(f"{site_name} **Getting your batch ready...**\n\nFinding the episodes..."))

    try:
        title = None
        download_eps = []




        if site_key == 'animedubhindi':
            finder = AnimeDubHindiFinder(st)
            result = await finder.get_info(url)

            title = result[0] if len(result) > 0 else None
            detected_season = result[1] if len(result) > 1 else 1
            latest_ep = result[2] if len(result) > 2 else None
            redirect_url = result[3] if len(result) > 3 else None
            episodes = result[4] if len(result) > 4 else {}

            if not title:
                return await msg.edit(font("**I could not open the series info**"))

            if not episodes:
                return await msg.edit(font("**No episodes found.**"))

            if season_num is None:
                season_num = detected_season or 1


            for ep_num in range(start_ep, end_ep + 1):
                if ep_num in episodes:
                    download_eps.append((ep_num, episodes[ep_num]))
                    print(f"   ✓ Episode {ep_num} found")




        elif site_key == 'rareanimes':
            finder = RareAnimesFinder(st)
            result = await finder.get_info(url)
            title = result[0] if len(result) > 0 else None
            detected_season = result[1] if len(result) > 1 else 1
            latest_ep = result[2] if len(result) > 2 else None
            eps = result[3] if len(result) > 3 else []

            if not title:
                return await msg.edit(font("**I could not open the series info**"))

            if not eps:
                return await msg.edit(font("**No episodes found.**"))

            if season_num is None:
                season_num = detected_season or 1


            for item in eps:
                ep_num = None
                ep_url = None

                if isinstance(item, tuple):
                    if len(item) >= 3:
                        ep_num = item[1]
                        ep_url = item[2]
                    elif len(item) == 2:
                        ep_num = item[0]
                        ep_url = item[1]
                elif isinstance(item, dict):
                    ep_num = item.get('episode', 0)
                    ep_url = item.get('url', '')

                if ep_num and ep_url and start_ep <= ep_num <= end_ep:
                    download_eps.append((ep_num, ep_url))
                    print(f"   ✓ Episode {ep_num} found")




        elif site_key == 'toono':
            if "/series/" not in url:
                return await msg.edit(font("**For Toono, please send a series link**\n\nFor example: `https://toono.in/series/anime-name`"))

            f = Finder(st)
            title, last_season, latest_ep, all_eps = await f.get_info(url)

            if not title:
                return await msg.edit(font("**I could not open the series info**"))

            if not all_eps:
                return await msg.edit(font("**No episodes found.**"))

            if season_num is None:
                season_num = last_season or 1


            for s, e, u in all_eps:
                if s == season_num and start_ep <= e <= end_ep:
                    download_eps.append((e, u))
                    print(f"   ✓ S{s}E{e} found")

        else:
            return await msg.edit(font("**Batch is not supported for this site**"))


        download_eps.sort(key=lambda x: x[0])

        if not download_eps:

            available_str = ""

            if site_key == 'animedubhindi' and episodes:
                available_eps = sorted(episodes.keys())
                if len(available_eps) > 10:
                    available_str = f"Ep {available_eps[0]}-{available_eps[-1]}"
                else:
                    available_str = f"Ep {', '.join(map(str, available_eps))}"
            elif site_key == 'rareanimes' and eps:
                ep_nums = []
                for item in eps:
                    if isinstance(item, tuple) and len(item) >= 2:
                        ep_nums.append(item[1])
                    elif isinstance(item, dict):
                        ep_nums.append(item.get('episode', 0))
                ep_nums = sorted([e for e in ep_nums if e > 0])
                if ep_nums:
                    available_str = f"Ep {ep_nums[0]}-{ep_nums[-1]}"
            elif site_key == 'toono' and all_eps:
                season_eps = [e for s, e, u in all_eps if s == season_num]
                if season_eps:
                    available_str = f"S{season_num} Ep {min(season_eps)}-{max(season_eps)}"

            return await msg.edit(font(f"""
**Episodes {start_ep}-{end_ep} were not found.**

**{title or 'Unknown'}** • Season {season_num}
Available: {available_str or 'Unknown'}
"""))


        found_nums = [ep[0] for ep in download_eps]
        missing = [i for i in range(start_ep, end_ep + 1) if i not in found_nums]

        missing_msg = ""
        if missing:
            if len(missing) <= 5:
                missing_msg = f"\n**Not found:** Ep {', '.join(map(str, missing))}"
            else:
                missing_msg = f"\n**Not found:** {len(missing)} episodes"


        content_key = f"batch_{site_key}_{hash(url)}_{start_ep}_{end_ep}"
        task = Task(uid, m.chat.id, "batch", content_key, url)
        task.series_name = title
        task.site_key = site_key
        # Series slug for fallbacks (e.g. Toono when a RareAnimes link
        # fails). From the season-page URL: ".../naruto-shippuden-season-10-..."
        # -> "naruto-shippuden". Falls back to the title in tasks.py.
        _m = re.search(r"/([a-z0-9]+(?:-[a-z0-9]+)*?)-season-\d+", url.lower())
        task.series_slug = _m.group(1) if _m else None
        # Batch -> set channel, guaranteed (5 Dec 2026): if a channel is
        # set for this anime, the batch goes there, not to DM. The
        # channel id is carried on the task (and copied to each episode
        # task in process_batch), so upload does not depend on fuzzy
        # name matching at upload time.
        from bot.utils.anime_settings import resolve_anime_channel
        _ch = resolve_anime_channel(title, _m.group(1) if _m else None, user_id=uid) if title else None
        if _ch:
            task.channel_only = True
            task.anime_channel_id = _ch["id"]
            task.channel_name = _ch.get("name") or title
        else:
            task.channel_only = False


        success, message = add_to_queue('batch', task, st, download_eps)

        dest_line = f"Channel: {getattr(task, 'channel_name', title)} (`{task.anime_channel_id}`)" if getattr(task, 'channel_only', False) else "Channel: Not set — it will go to your DM"
        await msg.edit(font(f"""
**Your batch is in the queue.**

{site_name}
**{title}**
Season {season_num} • Episodes {start_ep}-{end_ep}
Found: {len(download_eps)} episodes{missing_msg}
{dest_line}

**{message}**
"""))

    except Exception as e:
        print(f"Batch Error: {e}")
        traceback.print_exc()
        await msg.edit(font(f"**Something went wrong:** {str(e)[:100]}"))
