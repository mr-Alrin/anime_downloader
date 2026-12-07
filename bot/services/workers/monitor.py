



import re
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


# --- Automatic quality top-up (6 Dec 2026) ---
# Sites publish 360p first and add 720p/1080p later. The monitor grabs
# an episode as soon as it appears and marks it done (last_episode is
# saved before the download task is queued), so an episode grabbed
# early only ever gets the qualities that were up at that moment
# (Overgeared S01E11: only 360p, while Blue Box got all three because
# all three were already up when it was grabbed). Once an hour this
# re-checks episodes delivered in the last 24h that are missing
# qualities and queues a top-up task for the missing ones.
TOPUP_WINDOW_SECONDS = 24 * 3600
TOPUP_CHECK_INTERVAL = 3600
TOPUP_MIN_REQUEUE = 12 * 3600
TOPUP_MAX_PER_RUN = 3
TOPUP_EXPECTED_QUALITIES = 3

# Max episodes the monitor queues in one cycle (7 Dec 2026, Naruto
# backlog resume). Matches MAX_BATCH (10) and stays well under the
# 50-slot task queue, so a huge jump is worked through gradually
# instead of overflowing the queue and dropping episodes.
MAX_NEW_PER_CYCLE = 10

# --- Reconcile: re-queue seen-but-undelivered episodes (7 Dec 2026) ---
# last_episode is saved BEFORE the download tasks are queued, and the
# task queue lives only in memory — so a bot restart (for a fix, or a
# crash) wipes the queued episodes while the monitor already counts
# them as seen, and they are never retried on their own. The 07:58
# and 08:09 restarts did exactly this to Naruto 263-382. Once an hour
# this re-checks episodes at/below last_episode against the file-store
# for each subscriber's channel and re-queues the missing ones.
RECONCILE_CHECK_INTERVAL = 3600
RECONCILE_MIN_REQUEUE = 6 * 3600
RECONCILE_MAX_PER_RUN = 10

_last_topup_check = 0
_last_reconcile_check = 0


def _normalize_quality(q):
    m = re.search(r"(\d{3,4})", str(q or ""))
    return f"{m.group(1)}p" if m else None


def _topup_candidates():
    """Episodes delivered in the last 24h with fewer than 3 qualities
    stored for their channel.

    Returns [(slug, season, episode, channel_id, stored_qualities,
    latest_saved_at)], oldest delivery first. Derived from the
    file-store: each entry is keyed slug|s<season>e<episode>|<quality>
    and carries saved_at + channel_id.
    """
    now = int(time.time())
    groups = {}
    for key, entry in list(db.get("file_store", {}).items()):
        if not isinstance(entry, dict):
            continue
        saved_at = entry.get("saved_at") or 0
        if now - saved_at > TOPUP_WINDOW_SECONDS:
            continue
        try:
            slug, se, qpart = key.split("|")
            m = re.match(r"s(\d+)e(\d+)", se)
            season, episode = int(m.group(1)), int(m.group(2))
        except Exception:
            continue
        channel_id = entry.get("channel_id")
        if not channel_id:
            continue
        q = _normalize_quality(qpart) or _normalize_quality(entry.get("quality"))
        gkey = (slug, season, episode, int(channel_id))
        g = groups.setdefault(gkey, {"qualities": set(), "latest": 0})
        if q:
            g["qualities"].add(q)
        g["latest"] = max(g["latest"], saved_at)
    out = []
    for (slug, season, episode, channel_id), g in groups.items():
        if len(g["qualities"]) < TOPUP_EXPECTED_QUALITIES:
            out.append((slug, season, episode, channel_id, g["qualities"], g["latest"]))
    out.sort(key=lambda x: x[5])
    return out


async def _find_episode_url(data, season, episode):
    """(url, site_key) for one episode, Toono first, then RareAnimes.

    AnimeSalt is deliberately skipped for top-ups: its downloader has
    no per-quality store skip, so it would re-post qualities that are
    already in the channel.
    """
    from bot.services.anime_search import get_series_episodes

    sources = data.get("sources") or {}
    pairs = []
    if data.get("site_key") == "multi" and sources:
        pairs = [(s, sources[s]) for s in ("toono", "rareanimes") if sources.get(s)]
    else:
        url = data.get("monitor_url") or data.get("series_url")
        site = data.get("site_key")
        if not site and url:
            res = detect_website(url)
            site = res[0] if isinstance(res, tuple) else res
        if site in ("toono", "rareanimes") and url:
            pairs = [(site, url)]
    for site, url in pairs:
        try:
            _t, _ls, _latest, eps = await get_series_episodes(site, url)
        except Exception as e:
            print(f"   ⚠️ Top-up scan {site} error: {e}")
            continue
        for item in eps or []:
            try:
                if int(item[0]) == int(season) and int(item[1]) == int(episode):
                    return item[2], site
            except (TypeError, ValueError, IndexError):
                continue
    return None, None


async def _topup_check():
    """Queue top-up tasks for recently delivered episodes that are
    missing qualities. Throttled to once an hour, at most 3 episodes
    per run, at most one top-up per episode+channel per 12h. A top-up
    task downloads only the missing qualities (the Downloader skips
    stored ones) and posts them to the same channel."""
    global _last_topup_check
    now = time.time()
    if now - _last_topup_check < TOPUP_CHECK_INTERVAL:
        return
    _last_topup_check = now
    try:
        queued = db.get("topup_queued") or {}
        if not isinstance(queued, dict):
            queued = {}
        done = 0
        for slug, season, episode, channel_id, stored, _latest in _topup_candidates():
            if done >= TOPUP_MAX_PER_RUN:
                break
            tkey = f"{slug}|s{season}e{episode}|{channel_id}"
            if now - (queued.get(tkey) or 0) < TOPUP_MIN_REQUEUE:
                continue
            mkey = mdata = None
            for k, d in list(db.get("monitored", {}).items()):
                if d.get("paused"):
                    continue
                # 7 Dec 2026: the file-store slug is the short series slug
                # ('overgeared'), but normalize_slug(series_name) gives
                # 'overgeared-hindi-watch-download' (the title carries a
                # ' — Hindi Watch/Download' suffix), so this comparison
                # never matched and no top-up was ever queued. Match the
                # monitored key's slug instead ('multi_<slug>' for
                # multi-site monitors, plain <slug> otherwise).
                key_slug = k[6:] if k.startswith("multi_") else k
                if key_slug == slug or normalize_slug(d.get("series_name", "")) == slug:
                    mkey, mdata = k, d
                    break
            if not mdata:
                continue
            ep_url, site_key = await _find_episode_url(mdata, season, episode)
            if not ep_url:
                print(f"   ⚠️ Top-up: episode S{season}E{episode} of {slug} not on source anymore")
                continue
            title = mdata.get("series_name", slug)
            for sub in mdata.get("subscribers", []):
                try:
                    _sub_ch = anime_channel(slug, user_id=sub["user_id"])
                except Exception:
                    _sub_ch = None
                if not _sub_ch or int(_sub_ch["id"]) != int(channel_id):
                    continue
                task = Task(
                    sub["user_id"], sub["chat_id"], "episode",
                    f"{mkey}_ep{episode}_topup_{sub['user_id']}", ep_url,
                )
                task.series_name = title
                task.series_slug = slug
                task.episode = episode
                task.season = season
                task.site_key = site_key
                task.channel_only = True
                task.anime_channel_id = _sub_ch["id"]
                task.channel_name = _sub_ch.get("name") or title
                task.topup = True
                st = Status(bot, sub["chat_id"])
                await st.create(font(f"🔄 **Checking for missing qualities — Episode {episode}...**"))
                add_to_queue("single", task, st)
                queued[tkey] = int(now)
                done += 1
                print(f"   🔄 Top-up queued: {title} S{season}E{episode} -> {channel_id} (have {sorted(stored)})")
                await asyncio.sleep(2)
        if done:
            db["topup_queued"] = queued
            save_db()
    except Exception as e:
        print(f"   ⚠️ Top-up check failed: {e}")
        traceback.print_exc()


async def _reconcile_check():
    """Re-queue episodes the monitor marked as seen but that never
    reached a subscriber's channel. Throttled to once an hour, at
    most 10 episodes per run, at most one re-queue per
    episode+channel per 6h (a source that has no file for an episode
    must not be hammered every cycle)."""
    global _last_reconcile_check
    now = time.time()
    if now - _last_reconcile_check < RECONCILE_CHECK_INTERVAL:
        return
    _last_reconcile_check = now
    try:
        from bot.services.anime_search import get_series_episodes
        from bot.utils.file_store import episode_delivered_to_channel

        retry = db.get("reconcile_queued") or {}
        if not isinstance(retry, dict):
            retry = {}
        done = 0
        for key, data in list(db.get("monitored", {}).items()):
            if data.get("paused"):
                continue
            if done >= RECONCILE_MAX_PER_RUN:
                break
            if data.get("site_key") != "multi":
                continue
            sources = data.get("sources") or {}
            title = data.get("series_name", "Unknown")
            last_ep = data.get("last_episode", 0)
            last_season = data.get("last_season", 1)
            slug = key[6:] if key.startswith("multi_") else key
            # Enumerate every episode the sources list (Toono first).
            found = {}
            for site in ("toono", "animesalt", "rareanimes"):
                url = sources.get(site)
                if not url:
                    continue
                try:
                    _t, _ls, _latest, eps = await get_series_episodes(site, url)
                except Exception as e:
                    print(f"   ⚠️ Reconcile {site} error: {e}")
                    continue
                for item in eps or []:
                    try:
                        s, e, u = int(item[0]), int(item[1]), item[2]
                    except (TypeError, ValueError, IndexError):
                        continue
                    # Only episodes at/below the tracked point (already
                    # "seen"); newer ones are the normal new-episode path.
                    if s > last_season or (s == last_season and e > last_ep):
                        continue
                    if (s, e) not in found:
                        found[(s, e)] = {
                            "episode": e,
                            "season": s,
                            "url": u,
                            "site_key": site,
                        }
            if not found:
                continue
            for sub in data.get("subscribers", []):
                if done >= RECONCILE_MAX_PER_RUN:
                    break
                try:
                    _sub_ch = anime_channel(slug, user_id=sub["user_id"])
                except Exception:
                    _sub_ch = None
                if not _sub_ch:
                    continue
                ch_id = int(_sub_ch["id"])
                for (s, e) in sorted(found):
                    if done >= RECONCILE_MAX_PER_RUN:
                        break
                    if episode_delivered_to_channel(slug, s, e, ch_id):
                        continue
                    rkey = f"{slug}|s{s}e{e}|{ch_id}"
                    if now - (retry.get(rkey) or 0) < RECONCILE_MIN_REQUEUE:
                        continue
                    ep = found[(s, e)]
                    task = Task(
                        sub["user_id"], sub["chat_id"], "episode",
                        f"{key}_ep{e}_reconcile_{sub['user_id']}", ep["url"],
                    )
                    task.series_name = title
                    task.series_slug = slug
                    task.episode = e
                    task.season = s
                    task.site_key = ep.get("site_key")
                    task.channel_only = True
                    task.anime_channel_id = ch_id
                    task.channel_name = _sub_ch.get("name") or title
                    task.monitor = True
                    st = Status(bot, sub["chat_id"])
                    await st.create(font(f"📥 **Getting Episode {e}...**"))
                    add_to_queue("single", task, st)
                    retry[rkey] = int(now)
                    done += 1
                    print(f"   🔁 Reconcile queued: {title} S{s}E{e} -> {ch_id} (seen but never delivered)")
                    await asyncio.sleep(2)
        if done:
            db["reconcile_queued"] = retry
            save_db()
    except Exception as e:
        print(f"   ⚠️ Reconcile check failed: {e}")
        traceback.print_exc()


async def monitor():
    while True:
        try:
            if _sf or _rf:
                break

            for key, data in list(db.get('monitored', {}).items()):
                try:
                    # Paused (7 Dec 2026): /cancel all pauses monitoring
                    # for an anime so the monitor does not queue the next
                    # batch right after the user stopped it. /set_monitor
                    # clears the pause.
                    if data.get('paused'):
                        continue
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
                    # 7 Dec 2026: cap how many backlog episodes one cycle
                    # queues. A big jump (Naruto 215-500) used to queue
                    # everything at once; add_to_queue refuses past 50 and
                    # the monitor had already saved last_episode as the
                    # newest, so the refused episodes were lost for good
                    # (a restart also wipes the in-memory queue). Queue at
                    # most MAX_NEW_PER_CYCLE per cycle and only advance
                    # last_episode past episodes actually queued, so the
                    # rest are picked up by the next cycles.
                    if len(new_episodes) > MAX_NEW_PER_CYCLE:
                        new_episodes = new_episodes[:MAX_NEW_PER_CYCLE]
                        new_latest = new_episodes[-1]['episode']
                        if new_episodes[-1].get('season') is not None:
                            new_season = new_episodes[-1]['season']
                    ep_nums = [ep['episode'] for ep in new_episodes]

                    ep_list_str = ', '.join(str(e) for e in ep_nums)
                    # Alert season (7 Dec 2026): new_season is the
                    # season of the NEWEST episode (e.g. 22 for ep
                    # 500), which mislabels a batch that starts in
                    # an earlier season (ep 393 is season 19, not
                    # 22 — seen live 7 Dec 2026). Label the alert
                    # with the FIRST episode's season instead.
                    alert_season = new_season
                    if new_episodes and new_episodes[0].get('season') is not None:
                        alert_season = new_episodes[0]['season']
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

📺 **{title}** • Season {alert_season}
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
                                # Monitor (auto) task (7 Dec 2026): its
                                # failures are logged, never DM'd per
                                # episode (see _fail in tasks.py) — the
                                # owner already got the Fresh Episodes
                                # alert for this batch.
                                user_task.monitor = True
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

            await _topup_check()
            await _reconcile_check()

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
