



import time
import asyncio
import traceback

from bot.bot_instance import bot
from bot.config import MONITOR_NEW_EP_DELAY
from bot.database import db, save_db, Task, add_to_queue
from bot.utils import detect_website, get_key
from bot.utils.anime_settings import anime_channel, normalize_slug
from bot.utils.font import font
from bot.utils.status import Status
from bot.services.scrapers import (
    Finder, RareAnimesFinder, AnimeDubHindiFinder
)


async def _check_multi_sources(data, last_tracked_ep, monitored_season):
    """Name-based monitoring: check Toono, AnimeSalt and RareAnimes
    for new episodes of one anime.

    Returns (new_episodes, new_latest, new_season). new_episodes is a
    list of {'episode', 'season', 'url', 'site_key', 'data': None},
    deduplicated by (season, episode) with Toono preferred, then
    AnimeSalt, then RareAnimes.
    """
    from bot.services.anime_search import get_series_episodes

    sources = data.get("sources") or {}
    found = {}
    for site in ("toono", "animesalt", "rareanimes"):
        url = sources.get(site)
        if not url:
            continue
        try:
            _t, _last_season, _latest, eps = await get_series_episodes(site, url)
        except Exception as e:
            print(f"   ⚠️ Multi-monitor {site} error: {e}")
            continue
        if not eps:
            continue
        for item in eps:
            try:
                s, e, u = int(item[0]), int(item[1]), item[2]
            except (TypeError, ValueError, IndexError):
                continue
            is_new = (s > monitored_season) or (
                s == monitored_season and e > last_tracked_ep
            )
            if not is_new:
                continue
            key = (s, e)
            if key not in found or site == "toono":
                found[key] = {
                    "episode": e,
                    "season": s,
                    "url": u,
                    "site_key": site,
                    "data": None,
                }
    if not found:
        return [], last_tracked_ep, monitored_season
    new_season = max(s for s, _e in found)
    new_latest = max(e for s, e in found if s == new_season)
    new_episodes = [found[k] for k in sorted(found)]
    return new_episodes, new_latest, new_season



_sf = False
_rf = False





async def monitor():
    while True:
        try:
            if _sf or _rf:
                break

            for key, data in list(db.get('monitored', {}).items()):
                try:
                    intv = data.get('interval', 3)
                    lc = data.get('last_check', 0)

                    if time.time() - lc < intv * 60:
                        continue

                    db['monitored'][key]['last_check'] = time.time()

                    monitor_url = data.get('monitor_url') or data.get('series_url')
                    site_res = detect_website(monitor_url)
                    site_key = site_res[0] if isinstance(site_res, tuple) else site_res

                    title = data.get('series_name', 'Unknown')
                    last_tracked_ep = data.get('last_episode', 0)
                    monitored_season = data.get('last_season', 1)

                    new_episodes = []
                    new_latest = last_tracked_ep
                    new_season = monitored_season

                    if data.get('site_key') == 'multi':
                        new_episodes, new_latest, new_season = await _check_multi_sources(
                            data, last_tracked_ep, monitored_season
                        )

                    elif site_key == 'animedubhindi':
                        finder = AnimeDubHindiFinder()
                        episodes = await finder.parse_episodes(monitor_url)
                        if episodes:
                            for ep_num in sorted(episodes.keys()):
                                if ep_num > last_tracked_ep:
                                    new_episodes.append({
                                        'episode': ep_num,
                                        'data': episodes[ep_num],
                                        'url': monitor_url
                                    })
                                    if ep_num > new_latest:
                                        new_latest = ep_num

                    elif site_key == 'rareanimes':
                        finder = RareAnimesFinder()
                        _, _, latest_ep, eps = await finder.get_info(monitor_url)
                        if eps:
                            for item in eps:
                                if isinstance(item, tuple) and len(item) >= 3:
                                    s, e, u = item[0], item[1], item[2]
                                    if e > last_tracked_ep:
                                        new_episodes.append({
                                            'episode': e,
                                            'url': u,
                                            'data': None
                                        })
                                        if e > new_latest:
                                            new_latest = e
                                            new_season = s

                    elif site_key in ['toono', None]:
                        f = Finder()
                        _, last_season, latest_ep, eps = await f.get_info(monitor_url)
                        if eps:
                            season_eps = {}
                            for s, e, u in eps:
                                if s not in season_eps:
                                    season_eps[s] = []
                                season_eps[s].append((e, u))

                            if monitored_season in season_eps:
                                for e, u in season_eps[monitored_season]:
                                    if e > last_tracked_ep:
                                        new_episodes.append({
                                            'episode': e,
                                            'url': u,
                                            'data': None
                                        })
                                        if e > new_latest:
                                            new_latest = e

                            if last_season and last_season > monitored_season and last_season in season_eps:
                                new_season = last_season
                                for e, u in season_eps[last_season]:
                                    new_episodes.append({
                                        'episode': e,
                                        'url': u,
                                        'data': None
                                    })
                                    if e > new_latest:
                                        new_latest = e

                    if not new_episodes:
                        continue

                    new_episodes.sort(key=lambda x: x['episode'])
                    ep_nums = [ep['episode'] for ep in new_episodes]

                    ep_list_str = ', '.join(str(e) for e in ep_nums)
                    # 6 Dec 2026: the delay text was hardcoded "7 minutes"
                    # while the real delay is MONITOR_NEW_EP_DELAY (30s
                    # by default now). Show the real value.
                    if MONITOR_NEW_EP_DELAY < 60:
                        _delay_text = f"{MONITOR_NEW_EP_DELAY} seconds"
                    else:
                        _mins = MONITOR_NEW_EP_DELAY // 60
                        _delay_text = f"{_mins} minute{'s' if _mins != 1 else ''}"
                    for s in data['subscribers']:
                        try:
                            await bot.send_message(
                                s['chat_id'],
                                font(f"""
🔔 **Fresh Episodes Are Here!**

📺 **{title}** • Season {new_season}
🎬 Episodes: {ep_list_str} ({len(new_episodes)} new)

⏳ Grabbing them in {_delay_text}...
""")
                            )
                        except Exception as e:
                            print(f"   ⚠️ Notify failed: {e}")

                    await asyncio.sleep(MONITOR_NEW_EP_DELAY)

                    db['monitored'][key]['last_episode'] = new_latest
                    db['monitored'][key]['last_season'] = new_season
                    save_db()

                    for ep_info in new_episodes:
                        ep_num = ep_info['episode']
                        ep_url = ep_info.get('url', monitor_url)
                        ep_data = ep_info.get('data')

                        for sub in data['subscribers']:
                            try:
                                content_key = f"{key}_ep{ep_num}_{sub['user_id']}"
                                user_task = Task(
                                    sub['user_id'],
                                    sub['chat_id'],
                                    "episode",
                                    content_key,
                                    ep_url
                                )
                                user_task.series_name = title
                                user_task.episode = ep_num
                                user_task.season = ep_info.get('season', monitored_season)
                                user_task.site_key = ep_info.get('site_key') or site_key
                                # Per-user channels (6 Dec 2026): the
                                # episode goes to THIS subscriber's own
                                # channel for the anime — never the
                                # owner's or another subscriber's.
                                _sub_ch = anime_channel(
                                    normalize_slug(title), user_id=sub['user_id']
                                )
                                user_task.channel_only = bool(_sub_ch)
                                if _sub_ch:
                                    user_task.anime_channel_id = _sub_ch["id"]
                                    user_task.channel_name = _sub_ch.get("name") or title

                                if ep_data:
                                    user_task.episode_data = ep_data

                                user_st = Status(bot, sub['chat_id'])
                                await user_st.create(font(f"📥 **Getting Episode {ep_num}...**"))
                                add_to_queue('single', user_task, user_st)
                                await asyncio.sleep(2)
                            except Exception as e:
                                print(f"   ❌ Task failed: {e}")

                        if len(new_episodes) > 1:
                            await asyncio.sleep(5)

                except Exception as e:
                    print(f"Monitor error for {key}: {e}")
                    traceback.print_exc()

            await asyncio.sleep(60)

        except Exception as e:
            print(f"Monitor loop error: {e}")
            await asyncio.sleep(60)





def is_already_monitored(user_id, url):
    key = get_key(url)
    if not key:
        return False, None
    for k, data in db.get('monitored', {}).items():
        if k == key:
            for sub in data.get('subscribers', []):
                if sub['user_id'] == user_id:
                    return True, data.get('series_name')
    return False, None
