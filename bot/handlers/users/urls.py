
import asyncio
import traceback
from bs4 import BeautifulSoup

from bot.database import Task, add_to_queue, get_content_key
from bot.services.scrapers import (
    AnimeDubHindiFinder, AnimeSaltFinder, Finder, RareAnimesFinder,
    parse_animesalt_episode_url,
)
from bot.utils.status import Status
from bot.utils import (
    check_force_sub, clean_page_title, cooldown_check, detect_website,
    is_banned, premium_check, safe_request, update_cooldown,
)
from bot.utils.anime_settings import resolve_anime_channel
from bot.utils.font import font
import re


def _set_task_channel(task, title, url="", user_id=None):
    """Attach the set channel to a direct-link task (5 Dec 2026).

    Direct links (Toono etc.) used to create tasks with NO channel
    info, so uploads fell back to DM even when a channel was set.
    The URL slug is tried too: e.g. Toono's title is 'Ranma ½'
    (slug 'ranma-1-2') but the channel was set as 'Ranma Half' —
    the episode URL '.../episode/ranma-half-1x10/' carries the
    matching slug 'ranma-half'. The channel is resolved for the
    REQUESTER (task.user_id), never another user's channel.
    Returns the channel dict or None.
    """
    if user_id is None:
        user_id = getattr(task, "user_id", None)
    candidates = [t for t in [title] if t]
    if url:
        m = re.search(r"/(?:series|episode|movies?)/([a-z0-9]+(?:-[a-z0-9]+)*?)(?:-\d+x\d+)?/?(?:$|[?#])", url.lower())
        if m:
            task.series_slug = m.group(1)
            candidates.append(m.group(1))
    ch = resolve_anime_channel(*candidates, user_id=user_id) if candidates else None
    if ch:
        task.anime_channel_id = ch["id"]
        task.channel_only = True
        task.channel_name = ch.get("name") or title
    return ch


async def handle_url(c, m):
    uid = m.from_user.id
    cid = m.chat.id
    url = m.text.strip()

    if is_banned(uid):
        return await m.reply(font("🚫 You can't use this bot"))


    is_joined, fsub_markup = await check_force_sub(c, uid)
    if not is_joined:
        return await m.reply(font("🔒 **Please join the channel first!**\n\nSend /start"), reply_markup=fsub_markup)

    if not await premium_check(m):
        return

    if not await cooldown_check(m):
        return

    update_cooldown(uid)

    st = Status(c, cid)
    msg = await st.create(font("🔍 **Checking your link...**"))

    try:



        site_key, site_data = detect_website(url)

        if site_key:
            site_name = site_data['name']
            site_type = site_data['type']
            await msg.edit(font(f"{site_name} **found!**\n\n⏳ Working on it..."))
        else:
            site_name = "🔍 Unknown"
            site_type = "unknown"

        content_key = get_content_key(url)




        if "swift.multiquality" in url or "multiquality.click" in url or "liptron" in url.lower():
            await msg.edit(font("⚡ **Swift link found!**\n\n📥 Putting it in line..."))

            task = Task(uid, cid, "swift", content_key, url)
            task.series_name = "Swift Download"
            task.site_key = 'swift'

            success, message = add_to_queue('single', task, st)
            await msg.edit(font(f"""
⚡ **Swift**

📥 **{message}**
"""))
            return




        if "codedew.com/zipper" in url.lower():
            await msg.edit(font("🔗 **Codedew link found!**\n\n📥 Putting it in line..."))

            task = Task(uid, cid, "codedew", content_key, url)
            task.series_name = "Codedew Download"
            task.site_key = 'codedew'

            success, message = add_to_queue('single', task, st)
            await msg.edit(font(f"""
🔗 **Codedew**

📥 **{message}**
"""))
            return




        if site_key == 'gdflix' or ("gdflix" in url.lower() and "/file/" in url):
            await msg.edit(font(f"""
📦 **GDFlix link found!**

🔗 A direct file link — putting it in line...
"""))

            task = Task(uid, cid, "gdflix", content_key, url)
            task.series_name = "GDFlix Download"
            task.is_movie = True
            task.site_key = 'gdflix'

            success, message = add_to_queue('single', task, st)
            await msg.edit(font(f"""
📦 **GDFlix**

📥 **{message}**
"""))
            return




        if site_key == 'animedubhindi':
            await msg.edit(font(f"""
🎬 **AnimeDubHindi found!**

🔍 Looking for episodes...
"""))

            finder = AnimeDubHindiFinder(st)
            result = await finder.get_info(url)


            title = result[0] if len(result) > 0 else None
            season = result[1] if len(result) > 1 else 1
            latest_ep = result[2] if len(result) > 2 else None
            redirect_url = result[3] if len(result) > 3 else None
            episodes = result[4] if len(result) > 4 else {}

            if not title:
                return await msg.edit(font("❌ **I could not read this anime's page**"))

            if not episodes:
                return await msg.edit(font("❌ **No episodes here!**"))


            task = Task(uid, cid, "episode", content_key, url)
            task.series_name = title
            task.episode = latest_ep
            task.site_key = 'animedubhindi'

            if latest_ep and latest_ep in episodes:
                task.episode_data = episodes[latest_ep]

            qualities = []
            if latest_ep and latest_ep in episodes:
                qualities = list(episodes[latest_ep].get('qualities', {}).keys())
            qual_str = ', '.join(qualities) if qualities else 'Auto-detect'

            success, message = add_to_queue('single', task, st)

            await msg.edit(font(f"""
👽 **AnimeDubHindi**

🎬 **{title}**
🏝️ Season {season} • Newest Ep {latest_ep}
📊 Qualities: {qual_str} • Episodes in all: {len(episodes)}

📥 **{message}**
"""))
            return




        if site_key == 'rareanimes':
            await msg.edit(font(f"""
🎭 **RareAnimes found!**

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


            ep_url = None
            for item in eps:
                if isinstance(item, tuple) and len(item) >= 3:
                    s, e, u = item[0], item[1], item[2]
                    if e == latest_ep:
                        ep_url = u
                        break


            if not ep_url and eps:
                last = eps[-1]
                if isinstance(last, tuple) and len(last) >= 3:
                    ep_url = last[2]
                    latest_ep = last[1]

            if not ep_url:
                return await msg.edit(font("❌ **I could not find the episode link**"))


            task = Task(uid, cid, "episode", content_key, ep_url)
            task.series_name = title
            task.episode = latest_ep
            task.season = season
            task.site_key = 'rareanimes'

            success, message = add_to_queue('single', task, st)

            await msg.edit(font(f"""
🎭 **RareAnimes**

🎬 **{title}**
🏝️ Season {season} • Episode {latest_ep}
📊 Episodes in all: {len(eps)}

📥 **{message}**
"""))
            return




        if site_key == 'animesalt':
            # Direct AnimeSalt link: episode page downloads that episode,
            # series page queues the latest episode. MEGA links are used,
            # so this works on PC / Railway (MEGA is blocked in the dev VM).
            if "/episode/" in url:
                slug, season, episode = parse_animesalt_episode_url(url)
                if not slug:
                    return await msg.edit(font("❌ **I could not read this AnimeSalt episode link**"))
                series_name = slug.replace("-", " ").title()
                task = Task(uid, cid, "episode", content_key, url)
                task.series_name = series_name
                task.season = season
                task.episode = episode
                task.site_key = 'animesalt'
                # Channel routing fix (5 Dec 2026): carry the per-anime
                # channel on the task itself. The uploader used to look
                # the channel up only from the downloaded (MEGA) filename,
                # which does not slug-match 'Naruto Shippuden', so these
                # episodes went to DM even though a channel was set.
                _ch = resolve_anime_channel(series_name, user_id=uid)
                if _ch:
                    task.anime_channel_id = _ch["id"]
                    task.channel_only = True
                success, message = add_to_queue('single', task, st)
                await msg.edit(font(f"""
🧂 **AnimeSalt**

🎬 **{series_name}**
🏝️ Season {season} • Episode {episode}
{"🗄️ Channel: `" + str(_ch["id"]) + "`" if _ch else "👤 No channel set — I'll send it to you here"}

📥 **{message}**
"""))
                return
            if "/series/" in url:
                await msg.edit(font("""
🧂 **AnimeSalt series found!**

🔍 Getting the series info...
"""))
                finder = AnimeSaltFinder(st)
                title, last_season, latest_ep, eps = await finder.get_info(url)
                if not title or not eps:
                    return await msg.edit(font("❌ **I could not read this anime's page**"))
                ep_url = None
                for s, e, u in eps:
                    if s == last_season and e == latest_ep:
                        ep_url = u
                        break
                if not ep_url and eps:
                    ep_url = eps[-1][2]
                    last_season = eps[-1][0]
                    latest_ep = eps[-1][1]
                if not ep_url:
                    return await msg.edit(font("❌ **I could not find the episode link**"))
                task = Task(uid, cid, "episode", get_content_key(ep_url, title, latest_ep), ep_url)
                task.series_name = title
                task.season = last_season
                task.episode = latest_ep
                task.site_key = 'animesalt'
                _ch = resolve_anime_channel(title, user_id=uid)
                if _ch:
                    task.anime_channel_id = _ch["id"]
                    task.channel_only = True
                success, message = add_to_queue('single', task, st)
                await msg.edit(font(f"""
🧂 **AnimeSalt**

🎬 **{title}**
🏝️ Season {last_season} • Episode {latest_ep}

📥 **{message}**
"""))
                return
            return await msg.edit(font("❌ **Please send an AnimeSalt episode or series link**"))




        if site_key == 'toono' and "/series/" in url:
            await msg.edit(font(f"""
📺 **Toono series found!**

🔍 Getting the series info...
"""))

            f = Finder(st)
            title, last_season, latest_ep, eps = await f.get_info(url)

            if not title:
                return await msg.edit(font("❌ **I could not read this anime's page**"))

            if not eps:
                return await msg.edit(font("❌ **No episodes here!**"))


            ep_url = None
            for s, e, u in eps:
                if s == last_season and e == latest_ep:
                    ep_url = u
                    break

            if not ep_url and eps:
                ep_url = eps[-1][2]
                last_season = eps[-1][0]
                latest_ep = eps[-1][1]

            if ep_url:
                task = Task(uid, cid, "episode", get_content_key(ep_url, title, latest_ep), ep_url)
                task.series_name = title
                task.episode = latest_ep
                task.site_key = 'toono'
                _set_task_channel(task, title, ep_url)

                success, message = add_to_queue('single', task, st)
                await msg.edit(font(f"""
🎌 **Toono**

🎬 **{title}**
🏝️ Season {last_season} • Episode {latest_ep}

📥 **{message}**
"""))
            else:
                await msg.edit(font("❌ **I could not find the episode link**"))
            return




        if site_key == 'toono' and "/movies/" in url:
            await msg.edit(font(f"""
🎥 **Toono movie found!**

🔍 Getting the movie info...
"""))

            try:
                response = await asyncio.to_thread(safe_request, url)
                soup = BeautifulSoup(response.content, 'html.parser')
            except Exception as e:
                return await msg.edit(font(f"❌ **I could not connect**\n\n🔄 Please try again"))

            h1 = soup.find("h1")
            raw_title = h1.get_text(strip=True) if h1 else "Unknown Movie"
            title = clean_page_title(raw_title)

            task = Task(uid, cid, "movie", content_key, url)
            task.series_name = title
            task.is_movie = True
            task.site_key = 'toono'
            _set_task_channel(task, title, url)

            success, message = add_to_queue('single', task, st)
            await msg.edit(font(f"""
🎥 **Toono Movie**

🎬 **{title}**
🍿 Movie

📥 **{message}**
"""))
            return




        if site_key == 'toono':
            await msg.edit(font(f"""
🎌 **Toono found!**

🔍 Working on your link...
"""))


            f = Finder(st)
            title, last_season, latest_ep, eps = await f.get_info(url)

            if title and eps:
                ep_url = eps[-1][2] if eps else url
                latest_ep = eps[-1][1] if eps else 1

                task = Task(uid, cid, "episode", content_key, ep_url)
                task.series_name = title
                task.episode = latest_ep
                task.site_key = 'toono'
                _set_task_channel(task, title, ep_url)

                success, message = add_to_queue('single', task, st)
                await msg.edit(font(f"""
🎌 **Toono**

🎬 **{title}**
📔 Episode {latest_ep}

📥 **{message}**
"""))
            else:

                task = Task(uid, cid, "episode", content_key, url)
                task.series_name = "Toono Download"
                task.site_key = 'toono'
                _set_task_channel(task, "Toono Download", url)

                success, message = add_to_queue('single', task, st)
                await msg.edit(font(f"""
🎌 **Toono**

📥 **{message}**
"""))
            return




        if site_key is None:

            url_lower = url.lower()

            if "toono" in url_lower or "raretoons" in url_lower or "rareanimes" in url_lower:

                await msg.edit(font("🔍 **Trying it as RareAnimes...**"))

                finder = RareAnimesFinder(st)
                result = await finder.get_info(url)

                title = result[0] if len(result) > 0 else None
                season = result[1] if len(result) > 1 else 1
                latest_ep = result[2] if len(result) > 2 else None
                eps = result[3] if len(result) > 3 else []

                if title and eps:
                    ep_url = eps[-1][2] if isinstance(eps[-1], tuple) else eps[-1].get('url', url)

                    task = Task(uid, cid, "episode", content_key, ep_url)
                    task.series_name = title
                    task.episode = latest_ep
                    task.site_key = 'rareanimes'
                    _set_task_channel(task, title, ep_url)

                    success, message = add_to_queue('single', task, st)
                    await msg.edit(font(f"""
🎭 **RareAnimes**

🎬 **{title}**
📔 Episode {latest_ep}

📥 **{message}**
"""))
                    return




        await msg.edit(font(f"""
❌ **I don't know this kind of link**

🔗 `{url[:50]}...`

**Links I can use:**
🎌 Toono — toono.app/series/..., /episode/..., /movies/...
🎭 RareAnimes — rareanimes.buzz/..., raretoonsindia.me/...
🎬 AnimeDubHindi — animedubhindi.me/...
📦 GDFlix — gdflix.dev/file/...
⚡ Swift — swift.multiquality.click/...
"""))

    except Exception as e:
        print(f"URL Error: {e}")
        traceback.print_exc()
        await msg.edit(font(f"❌ **Something went wrong:** {str(e)[:100]}\n\n🔄 Please try again"))
