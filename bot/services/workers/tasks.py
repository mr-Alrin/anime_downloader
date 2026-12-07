



import os
import re
import time
import asyncio
import traceback

from pyrogram import enums

from bot.bot_instance import bot
from bot.config import MAX_FILE_SIZE, FILE_CLEANUP_TIME
from bot.database import active_downloads
from bot.utils import (
    fmt_bytes, clean_name,
    ensure_all_mp4, ensure_web_playable, process_downloaded_file,
    split_video, validate_file, detect_website,
    parse_filename, get_real_quality
)
from bot.utils.font import font
from bot.utils.status import Status
from bot.utils.anime_settings import destination_display
from bot.services.scrapers import (
    Downloader, Resolver, SmartCodedewResolver,
    GDFlixDownloader, AnimeDubHindiFinder
)
from bot.services.workers.uploader import Uploader


try:
    from selenium.webdriver.common.by import By
    from bot.services.selenium_fallback import get_driver
except ImportError:
    By = None
    get_driver = None


async def _try_animesalt_fallback(task, st):
    """Toono failed for this episode — try the same episode on AnimeSalt.

    Returns a list of downloaded file paths (possibly empty). Only used
    for Toono episode tasks (needs season + absolute episode number).
    MEGA is unreachable from the dev VM, so this returns [] there; on
    the user's PC / Railway it downloads for real.
    """
    print("   🧂 Toono failed — trying AnimeSalt fallback...")
    try:
        from bot.services.scrapers.animesalt import fetch_animesalt_episode_files
        files = await fetch_animesalt_episode_files(task, st)
        if files:
            print(f"   ✅ AnimeSalt fallback gave {len(files)} file(s)")
        return files or []
    except Exception as e:
        print(f"   ❌ AnimeSalt fallback error: {e}")
        return []


async def _notify_owner_toono_error(task, reason):
    """Tell the owner (DM) that Toono failed for an /anime task.

    Only for tasks flagged anime_flow (the /anime command flow). The
    channel batch and other flows keep their own reporting.
    """
    if not getattr(task, "anime_flow", False):
        return
    try:
        from bot.database import db as _db

        owner_id = _db.get("owner_id")
        if not owner_id:
            return
        await bot.send_message(owner_id, font(
            f"Toono didn't work: `{task.series_name or 'Unknown'}` "
            f"Ep `{getattr(task, 'episode', '?')}`\n\n"
            f"`{(reason or 'failed')[:120]}`\n\n"
            "Trying the next place..."
        ))
    except Exception as e:
        print(f"   ⚠️ Owner notify failed: {e}")


async def _try_rareanimes_fallback(task, st):
    """Try the same episode on RareAnimes. Returns files (maybe []).

    RareAnimes pages are season-numbered: the episode to find is the
    task's (season, episode) pair, not the absolute episode number
    (a Toono task for Naruto S10 Ep 215 is RareAnimes S10 Ep 19).
    The finder returns season-numbered episodes, so match season +
    episode when the task has a season, else episode only.
    """
    print("   🎭 Toono failed — trying RareAnimes fallback...")
    try:
        from bot.services.scrapers import Downloader, RareAnimesFinder
        from bot.services.scrapers.animesalt import series_slug_from_toono_url

        slug = series_slug_from_toono_url(getattr(task, "url", "") or "")
        if not slug:
            # Not a Toono URL (e.g. a RareAnimes/zipper task) — derive
            # the slug from the batch task / series title instead.
            slug = _slug_for_task(task)
        if not slug:
            return []
        url = f"https://www.rareanimes.foo/{slug}/"
        finder = RareAnimesFinder(st)
        _title, _season, _latest, eps = await finder.get_info(url)
        if not eps:
            print("   ❌ RareAnimes fallback: no episodes found")
            return []
        ep_num = getattr(task, "episode", None)
        season_num = getattr(task, "season", None)
        ep_url = None
        for item in eps:
            if isinstance(item, tuple) and len(item) >= 3:
                try:
                    if season_num and int(item[0]) != int(season_num):
                        continue
                    if ep_num and int(item[1]) == int(ep_num):
                        ep_url = item[2]
                        break
                except (TypeError, ValueError):
                    continue
        if not ep_url:
            print(f"   ❌ RareAnimes fallback: episode S{season_num}E{ep_num} not found")
            return []
        dl = Downloader(task, st)
        files = await dl.download(ep_url)
        if files:
            print(f"   ✅ RareAnimes fallback gave {len(files)} file(s)")
        return files or []
    except Exception as e:
        print(f"   ❌ RareAnimes fallback error: {e}")
        return []


async def _try_fallback_chain(task, st, reason):
    """Toono failed — notify owner, then RareAnimes, then AnimeSalt.

    For a RareAnimes task the chain is different: RareAnimes again is
    pointless, so try Toono first (its Juicy player is what the bot
    already knows how to download from), then AnimeSalt.

    Returns downloaded file paths (possibly empty). This is the /anime
    fallback chain: Toono -> RareAnimes -> AnimeSalt.
    """
    await _notify_owner_toono_error(task, reason)
    url = (getattr(task, "url", "") or "").lower()
    if getattr(task, "site_key", None) == "rareanimes" or "animetoonhindi" in url or "rareanimes" in url:
        files = await _try_toono_fallback(task, st)
        if files:
            return files
        return await _try_animesalt_fallback(task, st)
    files = await _try_rareanimes_fallback(task, st)
    if files:
        return files
    return await _try_animesalt_fallback(task, st)


def _slug_for_task(task):
    """Series slug for fallback lookups, from the batch task if set,
    else from the series title ("Naruto Shippuden Season 10 - ..." ->
    "naruto-shippuden"). RareAnimes titles carry an "All Season
    Hindi - Tamil – ..." suffix that must be stripped first, or the
    Toono / AnimeSalt lookups 404 (7 Dec 2026: the Toono fallback
    used "naruto-shippuden-all-season-hindi" and got HTTP 404)."""
    slug = getattr(task, "series_slug", None)
    if slug:
        from bot.utils.anime_settings import clean_series_slug
        cleaned = clean_series_slug(slug)
        if cleaned:
            return cleaned
    from bot.utils.anime_settings import series_slug_from_title
    name = (getattr(task, "series_name", "") or "").strip()
    if not name:
        return ""
    return series_slug_from_title(name)


async def _try_toono_fallback(task, st):
    """RareAnimes failed for this episode — try the same season/episode
    on Toono, whose player the bot already handles. Returns file paths
    (possibly empty).

    Why this exists (5 Dec 2026, Naruto S10 Ep 19-25 batch, 0/7):
    RareAnimes' WatchMultiQuality links are animetoonhindi.com/zipper/
    JS-player pages — no data-url / swift / codedew link for
    Resolver.get_hidden() to extract, so every episode failed in ~6s
    and the old fallback chain (RareAnimes again, then AnimeSalt from a
    Toono URL) could not even derive a slug from a zipper URL.
    """
    print("   📺 RareAnimes failed — trying Toono fallback...")
    try:
        from bot.services.scrapers import Finder
        slug = _slug_for_task(task)
        season = getattr(task, "season", None)
        episode = getattr(task, "episode", None)
        if not slug or not season or not episode:
            print(f"   ❌ Toono fallback: cannot derive slug/season/episode (slug={slug!r} S={season} E={episode})")
            return []
        f = Finder(st)
        _title, _last_season, _latest, all_eps = await f.get_info(
            f"https://toono.app/series/{slug}"
        )
        if not all_eps:
            print("   ❌ Toono fallback: no episodes found")
            return []
        ep_url = None
        for item in all_eps:
            try:
                if len(item) >= 3 and int(item[0]) == int(season) and int(item[1]) == int(episode):
                    ep_url = item[2]
                    break
            except (TypeError, ValueError):
                continue
        if not ep_url:
            # Toono numbers multi-season shows ABSOLUTELY (Naruto
            # Shippuden S2 = 33-53, so S2 E1 is episode 33), while the
            # RareAnimes task carries the SEASON-RELATIVE episode (1).
            # The exact match above then never fires. Fall back to the
            # episode-th entry of that season, in episode order — the
            # 1st entry of S2 is S2 E1 whatever the numbering is.
            season_eps = []
            for item in all_eps:
                try:
                    if len(item) >= 3 and int(item[0]) == int(season):
                        season_eps.append((int(item[1]), item[2]))
                except (TypeError, ValueError):
                    continue
            season_eps.sort(key=lambda x: x[0])
            idx = int(episode) - 1
            if 0 <= idx < len(season_eps):
                ep_url = season_eps[idx][1]
                print(f"   ℹ️ Toono fallback: S{season}E{episode} is "
                      f"Toono episode {season_eps[idx][0]}")
        if not ep_url:
            print(f"   ❌ Toono fallback: S{season}E{episode} not found")
            return []
        res = Resolver(st)
        hidden = await res.get_hidden(ep_url)
        if not hidden:
            print("   ❌ Toono fallback: no hidden link")
            return []
        swift = await res.get_swift(hidden)
        if not swift:
            print("   ❌ Toono fallback: no swift URL")
            return []
        dl = Downloader(task, st)
        files = await dl.download(swift)
        if files:
            print(f"   ✅ Toono fallback gave {len(files)} file(s)")
        return files or []
    except Exception as e:
        print(f"   ❌ Toono fallback error: {e}")
        return []


class _ChannelMirror:
    """Mirror DM progress into the destination channel (6 Dec 2026).

    User asked: while an episode is being processed for a set channel,
    the progress must be visible IN that channel, not only in DM. One
    transient message per episode task, created lazily on the first
    update, deleted when the task ends — success OR failure (7 Dec 2026:
    nothing the bot says may stay in a channel; even an error must not
    leave a note there, it goes to DM only). Every channel call is
    guarded — a channel hiccup can never break the upload. DM behaviour
    is unchanged: send() is DM-only and the batch summary never passes
    through this wrapper.
    """

    def __init__(self, c, dm_status, channel_id):
        self._c = c
        self._dm = dm_status
        self._ch_id = channel_id
        self._ch = None

    async def create(self, t):
        await self._dm.create(t)
        return self._dm.msg

    async def update(self, t, force=False, parse_mode=None):
        await self._dm.update(t, force=force, parse_mode=parse_mode)
        try:
            if self._ch is None:
                self._ch = Status(self._c, self._ch_id)
                await self._ch.create(t)
            else:
                await self._ch.update(t, force=force, parse_mode=parse_mode)
        except Exception:
            pass

    async def update_dm(self, t, force=False, parse_mode=None):
        # DM-only update: error and final texts must never be written
        # into the channel message (7 Dec 2026). Only the DM copy moves.
        await self._dm.update(t, force=force, parse_mode=parse_mode)

    async def send(self, t):
        return await self._dm.send(t)

    async def finish(self, ok):
        # Always delete the channel message — success or failure. The
        # posted videos are the record on success; on failure the error
        # goes to DM only (via update_dm / send), never to the channel.
        if self._ch is None or not self._ch.msg:
            return
        try:
            await self._ch.msg.delete()
        except Exception:
            pass


async def process_task(task, st):
    global active_downloads

    _ch_mirror = None
    try:
        task.status = "downloading"
        active_downloads[task.task_id] = task

        # Channel progress mirror: when this episode goes to a set
        # channel, show the same progress there. Lazy — no channel
        # message is created unless an update happens (file-store cache
        # hits return before any update, so nothing flashes).
        if getattr(task, "channel_only", False) and getattr(task, "anime_channel_id", None):
            try:
                _ch_mirror = _ChannelMirror(bot, st, int(task.anime_channel_id))
                st = _ch_mirror
            except Exception:
                _ch_mirror = None

        def is_cancelled():
            return task.cancelled

        async def _fail(msg):
            # Top-up tasks run in the background — a failure is logged,
            # never messaged to the user (no "Download didn't work"
            # spam in DM for a silent quality re-check).
            if getattr(task, "topup", False):
                print(f"   🔄 Top-up failed quietly: {msg}")
                task.status = "failed"
                return False
            # Monitor (auto) tasks: the owner already gets the
            # "Fresh Episodes" alert, and when a source is down every
            # episode of a backlog fails the same way — one DM per
            # failed episode spams the DM (10+ identical "Download
            # didn't work" messages seen live 7 Dec 2026). Log it
            # only; the missing episodes are visible in the channel
            # (nothing arrives) and in /log, and the monitor's
            # reconcile re-queues them.
            if getattr(task, "monitor", False):
                print(f"   📺 Monitor task failed quietly: {msg}")
                task.status = "failed"
                return False
            # DM-only: the error must never be written into the channel
            # message (7 Dec 2026) — finish() deletes that message.
            # force=True: the error must show even if a progress update
            # landed <5s ago (Status throttles non-forced updates).
            await st.update_dm(font(msg), force=True)
            task.status = "failed"
            return False


        site_key, site_data = detect_website(task.url)

        if site_key and isinstance(site_data, dict):
            site_name = site_data.get('name', site_key)
            site_type = site_data.get('type', 'unknown')
        else:
            site_name = site_key or "Unknown"
            site_type = site_key or "unknown"

        print(f"\n{'='*60}")
        print(f"🌐 Website: {site_name}")
        print(f"🔗 URL: {task.url[:60]}...")
        print(f"{'='*60}")

        # File-store check (5 Dec 2026): if this episode is already in
        # its set channel, serve it from the store — no re-download.
        # - Batch for that channel: the file is already there, so the
        #   episode counts as delivered without re-posting a duplicate.
        # - DM / single request: the stored file_id is sent to the
        #   requester. A dead file_id drops the entry and falls through
        #   to a normal download.
        try:
            from bot.utils.file_store import lookup_file_entry, drop_file_entry
            from bot.utils.anime_settings import resolve_anime_channel as _resolve_ch
            _slug = getattr(task, "series_slug", None) or _slug_for_task(task)
            _season = getattr(task, "season", None)
            _ep = getattr(task, "episode", None)
            # Top-up tasks (6 Dec 2026) skip the episode-level
            # short-circuit below: the episode IS already partly in
            # the channel — that is the point. Fetching the missing
            # qualities is the job; any cached quality would end the
            # task here as "already in channel".
            _cached = None if getattr(task, "topup", False) else (
                lookup_file_entry(_slug, _season, _ep) if (_slug and _season and _ep) else None
            )
            if _cached:
                _ch = _resolve_ch(getattr(task, "series_name", None), _slug, user_id=getattr(task, "user_id", None))
                if not _ch and getattr(task, "anime_channel_id", None):
                    _ch = {"id": getattr(task, "anime_channel_id", None)}
                if _ch and _cached.get("channel_id") and int(_cached["channel_id"]) == int(_ch["id"]):
                    print(f"   🗄️ File-store hit: {_cached.get('key')} — already in channel, skipping download")
                    task.valid_files = ["__cached__"]
                    task.file_sizes = {"__cached__": _cached.get("size") or 0}
                    task.channel_uploaded = True
                    task.from_cache = True
                    task.status = "completed"
                    # 'both' still needs its DM copy from the store —
                    # fall through to the DM send below instead of
                    # returning here. Any other mode is done already.
                    if getattr(task, "delivery_mode", None) != "both":
                        return True
                try:
                    from bot.services.workers.channel_upload import channel_caption
                    _cap = channel_caption(
                        _cached.get("anime") or getattr(task, "series_name", ""),
                        _cached.get("season") or _season,
                        _cached.get("episode") or _ep,
                        _cached.get("quality") or "720p", "Hindi",
                        size_bytes=_cached.get("size"),
                    )
                    await bot.send_video(
                        chat_id=task.chat_id, video=_cached["file_id"],
                        caption=_cap, supports_streaming=True,
                        parse_mode=enums.ParseMode.HTML,
                    )
                    print(f"   🗄️ File-store hit: {_cached.get('key')} — sent from store, no download")
                    task.valid_files = ["__cached__"]
                    task.file_sizes = {"__cached__": _cached.get("size") or 0}
                    task.from_cache = True
                    task.status = "completed"
                    return True
                except Exception as _e:
                    print(f"   ⚠️ File-store send failed ({_e}) — dropping entry, downloading instead")
                    drop_file_entry(_cached.get("key"))
        except Exception as _e:
            print(f"   ⚠️ File-store check failed: {_e}")

        files = []


        if site_type in ['gdflix', 'gdflix_direct'] or site_key == 'gdflix':
            await st.update(font(f"""
{site_name} **found!**

🎬 **{task.series_name}**
📔 Episode: {task.episode or 'N/A'}

🔍 Getting the download links...
"""), force=True)

            dl = GDFlixDownloader(task, st)
            if "gdflix" in task.url and "/file/" in task.url:
                result = await dl.download_from_gdflix(task.url)
                if result:
                    files = [result]
            elif hasattr(task, 'episode_data') and task.episode_data:
                files = await dl.download_all_qualities(task.episode_data)
            else:
                finder = AnimeDubHindiFinder(st)
                title, season, latest_ep, redirect_url, episodes = await finder.get_info(task.url)
                if episodes and latest_ep in episodes:
                    task.episode_data = episodes[latest_ep]
                    files = await dl.download_all_qualities(task.episode_data)


        elif site_key == 'animesalt' or site_type == 'animesalt':
            # Direct AnimeSalt episode link pasted by the user (or queued
            # from an AnimeSalt series page). Downloads every quality the
            # episode table offers via its MEGA links.
            await st.update(font(f"""
{site_name} **found!**

🎬 **{task.series_name}**
📔 Episode: {task.episode or 'N/A'}

🧂 Getting it from AnimeSalt (MEGA)...
"""), force=True)

            from bot.services.scrapers.animesalt import download_animesalt_episode_url
            files = await download_animesalt_episode_url(
                task.url, getattr(task, "directory", None), st
            )


        elif site_type in ['codedew', 'codedew_direct', 'swift', 'swift_direct', 'rareanimes'] or site_key in ['toono', 'rareanimes', None]:
            await st.update(font(f"""
{site_name if site_key else '🔍 Working on it'} **found!**

🎬 **{task.series_name}**
📔 Episode: {task.episode or 'N/A'}

🔗 Finding the download link...
"""), force=True)

            swift = None
            salt_files = None
            if "swift.multiquality" in task.url or "multiquality" in task.url.lower():
                swift = task.url
                print(f"✅ Direct Swift URL")
            elif "codedew.com" in task.url.lower():
                print(f"🔗 Codedew: {task.url[:60]}...")
                await st.update(font(f"""
🔗 **Working on the Codedew link...**
🎬 **{task.series_name}** • Episode {task.episode or 'N/A'}
"""), force=True)

                try:
                    resolver = SmartCodedewResolver(st)
                    cdn_url = await resolver.resolve(task.url)
                    if cdn_url and 'cdn/ziptron' in cdn_url:
                        swift = cdn_url
                        print(f"   ✅ Smart resolved: {swift[:60]}...")
                except Exception as e:
                    print(f"   ⚠️ SmartResolver error: {e}")


                if not swift and get_driver and By:
                    print(f"\n   🌐 SELENIUM FALLBACK starting...")
                    driver = None
                    try:
                        driver = get_driver()
                        driver.set_page_load_timeout(45)
                        driver.get(task.url)
                        await asyncio.sleep(10)

                        for browser_step in range(5):
                            current_url = driver.current_url
                            if 'cdn/ziptron' in current_url:
                                swift = current_url
                                break

                            page_source = driver.page_source
                            cdn_match = re.search(
                                r'(https?://[^\s"\']*cdn/ziptron\.php/?\?[^\s"\']+)',
                                page_source
                            )
                            if cdn_match:
                                swift = cdn_match.group(1)
                                break

                            try:
                                btn = driver.find_element(By.ID, 'mainActionBtn')
                                href = btn.get_attribute('href')
                                if href and 'javascript' not in href.lower() and href != '#':
                                    if 'cdn/ziptron' in href:
                                        swift = href
                                        break
                                    else:
                                        driver.get(href)
                                        await asyncio.sleep(8)
                                        continue
                            except:
                                pass

                            await asyncio.sleep(3)

                        if not swift:
                            final_url = driver.current_url
                            if 'codedew' in final_url or 'multiquality' in final_url:
                                swift = final_url

                        driver.quit()
                    except Exception as e:
                        print(f"   ❌ Selenium error: {e}")
                        if driver:
                            try: driver.quit()
                            except: pass

                if not swift:
                    await st.update(font("❌ **Didn't work: couldn't open that link**"))
                    task.status = "failed"
                    return False

                task.swift_url = swift
            else:
                print(f"🔍 Extracting from episode page...")
                res = Resolver(st)
                hidden = await res.get_hidden(task.url)
                if not hidden:
                    # Toono gave no hidden link (the Ep 208-225 failure).
                    # Fallback chain: RareAnimes, then AnimeSalt.
                    # Top-up tasks never run the fallback chain: AnimeSalt
                    # has no per-quality store skip, so it would re-post
                    # qualities that are already in the channel.
                    salt_files = None if getattr(task, "topup", False) else await _try_fallback_chain(task, st, "Link not found")
                    if not salt_files:
                        return await _fail("❌ **Didn't work: no link found**")
                else:
                    swift = await res.get_swift(hidden)
                    if not swift:
                        salt_files = None if getattr(task, "topup", False) else await _try_fallback_chain(task, st, "Player URL not found")
                        if not salt_files:
                            return await _fail("❌ **Didn't work: no player link found**")

            if salt_files:
                files = salt_files
            else:
                dl = Downloader(task, st)
                files = await dl.download(swift)
                if not files and site_key in ("toono", "rareanimes") and not getattr(task, "topup", False):
                    # Swift resolved but the scan found 0 files (Ep 215:
                    # hidden link extracted fine, Juicy player read timed
                    # out, Selenium found no download buttons, 3 scan
                    # attempts, 0 files). Try the fallback chain
                    # (RareAnimes, then AnimeSalt — or Toono first for a
                    # RareAnimes task) before failing.
                    salt_files = await _try_fallback_chain(task, st, "Download returned 0 files")
                    if salt_files:
                        files = salt_files
        else:
            await st.update(font(f"""
❌ **This Site Isn't Supported**

🔗 Link: {task.url[:49]}...
Sites that work: toono.app, rareanimes.foo, animedubhindi.me, gdflix.dev
"""))
            task.status = "failed"
            return False

        if task.cancelled:
            await st.update(font("❌ **Stopped!** The files were cleared."), force=True)
            task.cleanup()
            task.status = "cancelled"
            return False

        if not files:
            if getattr(task, "topup_nothing_new", False):
                # The source offers only qualities already in the
                # channel — nothing to do, and not a failure.
                print("   🗄️ Top-up: nothing new for this episode")
                task.status = "completed"
                return True
            return await _fail("❌ **Download didn't work: nothing came through**")

        processed_files = []
        for f in files:
            if not os.path.exists(f):
                continue
            result = await process_downloaded_file(f, task.directory)
            processed_files.extend(result)

        files = processed_files
        if not files:
            await st.update(font("❌ **No videos found after checking the files**"))
            task.status = "failed"
            return False

        final_files = []
        for f in files:
            if validate_file(f)[0]:
                file_size = os.path.getsize(f)
                if file_size > MAX_FILE_SIZE:
                    split_parts = await split_video(f, task.directory, st)
                    final_files.extend(split_parts)
                else:
                    final_files.append(f)

        if not final_files:
            await st.update(font("❌ **No good files left after checking**"))
            task.status = "failed"
            return False

        final_files = ensure_all_mp4(final_files)
        task.files = final_files
        valid_files = [f for f in final_files if validate_file(f)[0]]
        task.valid_files = valid_files
        task.file_sizes = {f: os.path.getsize(f) for f in valid_files if os.path.exists(f)}

        # Web-playable codecs (6 Dec 2026): Telegram Web cannot play
        # HEVC — the file uploads fine but shows "can't be played on
        # Telegram Web" (Blue Box S2 E09). Re-encode non-H.264/AAC
        # files to H.264+AAC in place; H.264+AAC files pass through
        # untouched, and a failed transcode never fails the episode
        # (the original is kept).
        valid_files = [await ensure_web_playable(f, st=st) for f in valid_files]
        task.valid_files = valid_files
        task.file_sizes = {f: os.path.getsize(f) for f in valid_files if os.path.exists(f)}

        if task.cancelled:
            await st.update(font("❌ **Stopped!** The files were cleared."), force=True)
            task.cleanup()
            task.status = "cancelled"
            return False

        task.status = "uploading"
        up = Uploader(bot, st, task)
        await up.upload_all()

        total = sum(task.file_sizes.values())
        flist_items = []
        for f in valid_files:
            fname = clean_name(os.path.basename(f))
            quality = get_real_quality(f)
            size = task.file_sizes.get(f, 0)
            if "_Part" in fname:
                flist_items.append(f"✅ {fname} - {fmt_bytes(size)}")
            else:
                flist_items.append(f"✅ {fname} - {quality}")

        flist = "\n".join(flist_items)
        file_info = parse_filename(os.path.basename(valid_files[0])) if valid_files else {}
        display_name = file_info.get('name', task.series_name)

        split_notice = "\n\n✂️ **Heads up:** a big file was cut into parts" if any("_Part" in os.path.basename(f) for f in valid_files) else ""

        if file_info.get('is_movie') or getattr(task, 'is_movie', False):
            complete_msg = f"""
🎉 **Your Movie Is Ready!**

🎬 **{display_name}**

{flist}

💾 Total size: {fmt_bytes(total)} • 👥 Sent to: {destination_display(task)}{split_notice}
"""
        else:
            ep = file_info.get('episode', task.episode)
            complete_msg = f"""
🎉 **Episode {ep} Is Ready!**

📺 **{display_name}**

{flist}

💾 Total size: {fmt_bytes(total)} • 👥 Sent to: {destination_display(task)}{split_notice}
"""

        # DM-only: the completion summary must never sit in the channel
        # (7 Dec 2026) — finish() deletes the channel progress message.
        await st.update_dm(font(complete_msg), force=True, parse_mode=enums.ParseMode.HTML)
        task.status = "completed"
        task.upload_success = True
        return True

    except Exception as e:
        print(f"❌ [ERROR] Process task failed: {e}")
        traceback.print_exc()
        try:
            await st.send(font(f"❌ Something went wrong: {str(e)[:100]}"))
        except:
            pass
        task.status = "failed"
        task.upload_success = False
        return False

    finally:
        if _ch_mirror is not None:
            try:
                await _ch_mirror.finish(task.status == "completed")
            except Exception:
                pass

        if task.task_id in active_downloads:
            del active_downloads[task.task_id]

        if task.cancelled:
            task.cleanup()
        elif not hasattr(task, 'is_batch_child') or not task.is_batch_child:


            from bot.services.workers.runner import delayed_cleanup
            asyncio.create_task(delayed_cleanup(task, FILE_CLEANUP_TIME))
