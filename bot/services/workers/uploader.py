





import os
import re
import shutil
import time
import asyncio
import traceback
from difflib import SequenceMatcher

from pyrogram.errors import FloodWait

from bot.config import PROGRESS_UPDATE_INTERVAL, THUMB_DIR
from bot.database import db, save_db, upload_semaphore
from bot.utils import (
    fmt_bytes, fmt_time, progress_bar, make_caption,
    make_thumb, video_info, get_real_quality, clean_anime_name,
    extract_season_episode_from_filename,
    validate_file, apply_metadata, smart_thumb_match,
    clean_unwanted_tags, parse_filename, get_audio_language
)
from bot.utils.anime_settings import (
    anime_channel,
    anime_rename,
    anime_thumb_entry_path,
    anime_thumb_file_id,
    anime_thumb_path,
    apply_rename_template,
    normalize_slug,
    resolve_anime_channel,
)
from bot.utils.font import font
from bot.services.workers.channel_upload import ChannelUploadMixin


def _is_persistent_thumb(thumb, thumb_id, anime_slug, cid):
    """True when `thumb` is the persistent /set_thumb file for this anime.

    Only temp thumbs (auto_/dl_ files) may be deleted after an upload.
    The persistent file is exactly the path stored in the db entry for
    this anime — that one check covers every real path: thumb_id was
    the entry path (thumb == entry path), or the file was restored to
    it from its file_id (thumb == entry path, thumb_id a file_id).
    (An earlier version also returned True whenever thumb == thumb_id
    as paths — that would have protected a temp file if any caller
    ever passed one as thumb_id, so it was removed 7 Dec 2026.)
    """
    if not thumb or not os.path.isfile(thumb):
        return False
    entry_path = anime_thumb_entry_path(anime_slug, user_id=cid)
    return bool(entry_path) and os.path.abspath(thumb) == os.path.abspath(entry_path)


def _resolve_thumb_for_upload(display_name, task, uid):
    """(thumb, slug) — the per-anime thumb for this upload.

    thumb is a local path or a Telegram file_id (upload_to_user
    re-downloads a file_id). Slugs are tried best-first: the filename
    slug (clean_anime_name of the downloaded file — verified 7 Dec
    2026 against the real Iruma-kun / Naruto / Overgeared / Blue Box
    filenames, it is exactly the /set_thumb slug), then the task's
    series slug (covers odd source filenames that clean to something
    else). Per slug, the file on disk wins, else the stored file_id.
    Returns (None, slug) when no per-anime thumb exists.
    """
    filename_slug = normalize_slug(display_name) or normalize_slug(
        getattr(task, "series_name", "") or ""
    )
    task_slug = normalize_slug(getattr(task, "series_slug", "") or "")
    for cand in dict.fromkeys([filename_slug, task_slug]):
        if not cand:
            continue
        thumb = anime_thumb_path(cand, user_id=uid) or anime_thumb_file_id(cand, user_id=uid)
        if thumb:
            return thumb, cand
    return None, filename_slug


class Uploader(ChannelUploadMixin):

    def __init__(self, c, st, task):
        self.c = c
        self.st = st
        self.task = task


        self.start = None
        self.last = 0
        self.name = ""
        self.num = 0
        self.total = 0


        self.current_quality = "Unknown"
        self.current_language = "Unknown"
        self.current_season = "N/A"
        self.current_episode = "N/A"


        self.dm_done = False
        self.channel_done = False
        self.channel_total = 0
        self.channel_completed = 0
        self.is_uploading_to_channel = False
        self.channel_name = ""
        self.channel_id = ""
        self._channel_preferred_cache = None




    async def prog(self, cur, tot):
        if not self.start:
            self.start = time.time()
        el = time.time() - self.start
        spd = cur / el if el > 0 else 0
        pct = (cur / tot * 100) if tot > 0 else 0
        eta = (tot - cur) / spd if spd > 0 else 0
        now = time.time()

        if now - self.last >= PROGRESS_UPDATE_INTERVAL:
            bar = progress_bar(pct)


            batch_line = ""
            if self.task.batch_mode:
                batch_line = f"\n📑 Batch: Episode {self.task.current_episode} of {self.task.total_episodes}"


            dm_icon = "✅" if self.dm_done else "⏳"


            if self.channel_total > 0:
                if self.channel_completed >= self.channel_total:
                    channel_line = "\n🗄️ Channel: ✅"
                elif self.is_uploading_to_channel:
                    channel_line = f"\n🗄️ Channel: ⏳"
                    channel_line += f"\n📛 {self.channel_name} (`{self.channel_id}`)"
                else:
                    channel_line = "\n🗄️ Channel: ❌"
            else:
                channel_line = "\n🗄️ Channel: ➖ (No channel)"


            if self.is_uploading_to_channel:
                upload_header = "📤 **Sending To The Channel...**"
                target_line = f"🗄️ → {self.channel_name}"
            else:
                upload_header = "📤 **Sending To Your DM...**"
                target_line = "👤 → Your DM"

            await self.st.update(font(f"""
{upload_header}

🎬 **{self.name}** • S{self.current_season} Ep {self.current_episode}
🎥 {self.current_quality} • 🎙️ {self.current_language}
👤 Your DM: {dm_icon}{channel_line}

{bar} **{pct:.1f}%**
📦 {fmt_bytes(cur)} / {fmt_bytes(tot)} • ⚡ {fmt_bytes(spd)}/s • ⏱️ {fmt_time(eta)}

📊 File {self.num} of {self.total} | {target_line}{batch_line}

❌ Stop it: `/cancel {self.task.cancel_id}`
"""))
            self.last = now




    def _get_file_details(self, filepath):
        raw = os.path.basename(filepath)

        quality = get_real_quality(filepath)
        language = get_audio_language(filepath)
        if not language or language == "Unknown":
            language = "Detecting..."

        season, episode = extract_season_episode_from_filename(raw)
        if not season or not episode:
            info = parse_filename(raw)
            if not season:
                season = info.get('season')
            if not episode:
                episode = info.get('episode')

        task_season = getattr(self.task, 'season', None)
        task_episode = getattr(self.task, 'episode', None)
        try:
            if task_season and int(task_season) > 0:
                season = task_season
        except (TypeError, ValueError):
            pass
        try:
            if task_episode and int(task_episode) > 0:
                episode = task_episode
        except (TypeError, ValueError):
            pass

        return {
            'quality': quality or "Unknown",
            'language': language,
            'season': season or 'N/A',
            'episode': episode or getattr(self.task, 'episode', None) or 'N/A'
        }

    def _get_channel_language_display(self, languages):
        if languages.lower() == 'all':
            return "All Audio"
        return ', '.join(l.strip().capitalize() for l in languages.replace('+', ',').split(','))




    async def upload_to_user(self, cid, path, anime, thumb_id=None):
        global upload_semaphore

        async with upload_semaphore:
            try:
                is_valid, reason = validate_file(path)
                if not is_valid:
                    print(f"   ❌ Invalid file: {reason}")
                    return False, None

                sz = os.path.getsize(path)
                raw = os.path.basename(path)
                dur, w, h = video_info(path)

                clean_file = clean_unwanted_tags(raw, cid)
                clean_file = re.sub(r'\.(mp4|mkv|avi|webm)$', '', clean_file, flags=re.I)

                display_name = clean_anime_name(clean_file)
                if not display_name or display_name in ["Unknown", "Direct Download", "Download", ""]:
                    display_name = clean_anime_name(anime)
                if not display_name or display_name in ["Unknown", ""]:
                    display_name = anime

                details = self._get_file_details(path)
                self.name = display_name
                self.current_quality = details['quality']
                self.current_language = details['language']
                self.current_season = details['season']
                self.current_episode = details['episode']
                self.dm_done = False
                self.is_uploading_to_channel = False
                self.start = time.time()
                self.last = 0

                # Delivery choice (6 Dec 2026): what the user picked.
                # - 'dm': DM only — never touch the channel, even if
                #   one is set for this anime.
                # - 'both': DM + channel — DM upload runs (channel_only
                #   False) but the channel list below is still filled.
                # - 'channel' / None: old behaviour — a set channel
                #   makes it channel-only.
                mode = getattr(self.task, "delivery_mode", None)
                anime_slug = normalize_slug(display_name) or normalize_slug(anime)
                if mode == "dm":
                    per_anime_channel = None
                else:
                    per_anime_channel = resolve_anime_channel(
                        getattr(self.task, "series_slug", None),
                        getattr(self.task, "series_name", None),
                        display_name,
                        anime,
                        clean_file,
                        user_id=self.task.user_id,
                    )
                    if per_anime_channel is None and getattr(self.task, 'anime_channel_id', None):
                        per_anime_channel = {
                            'id': self.task.anime_channel_id,
                            'name': display_name,
                        }
                    if per_anime_channel is None:
                        per_anime_channel = anime_channel(anime_slug, user_id=self.task.user_id)
                if mode in ("dm", "both"):
                    channel_only = False
                else:
                    channel_only = getattr(self.task, 'channel_only', False) or bool(per_anime_channel)
                if not hasattr(self.task, 'channel_uploaded'):
                    self.task.channel_uploaded = False

                user_channels = []
                if per_anime_channel:
                    user_channels = [{
                        'anime': per_anime_channel.get('name') or display_name,
                        'id': per_anime_channel['id'],
                        'name': per_anime_channel.get('name') or display_name,
                    }]
                self.channel_total = len(user_channels)
                self.channel_completed = 0
                self.channel_done = False

                thumb = None
                if thumb_id and os.path.isfile(thumb_id):
                    # Per-anime thumbnail is already a local file.
                    thumb = thumb_id
                elif thumb_id:
                    tp = os.path.join(THUMB_DIR, f"dl_{cid}_{int(time.time())}.jpg")
                    try:
                        await self.c.download_media(thumb_id, file_name=tp)
                        if os.path.exists(tp) and os.path.getsize(tp) > 0:
                            thumb = tp
                            # Heal a missing persistent thumb: the file
                            # on disk was deleted by the old uploader,
                            # but the db entry still knows where it
                            # belongs — put it back so the next episode
                            # finds the file directly instead of
                            # re-downloading the file_id every time.
                            # Only when this file_id IS the per-anime
                            # thumb (a /thum-system file_id must never
                            # be copied over a per-anime path).
                            if thumb_id == anime_thumb_file_id(anime_slug, user_id=cid):
                                entry_path = anime_thumb_entry_path(anime_slug, user_id=cid)
                                if entry_path:
                                    try:
                                        os.makedirs(os.path.dirname(entry_path), exist_ok=True)
                                        shutil.copyfile(tp, entry_path)
                                        thumb = entry_path
                                        try:
                                            os.remove(tp)
                                        except Exception:
                                            pass
                                    except Exception as _e:
                                        print(f"   ⚠️ Thumb restore failed: {_e}")
                    except Exception as e:
                        print(f"   ⚠️ Thumb download failed: {e}")

                if not thumb:
                    tp = os.path.join(THUMB_DIR, f"auto_{self.task.task_id}_{int(time.time())}.jpg")
                    thumb = make_thumb(path, tp)

                final_path = path
                upload_filename = display_name

                if cid in db.get('metadata', {}):
                    user_meta = db['metadata'][cid]
                    tag = user_meta.get('tag', '')
                    if tag:
                        print(f"   🏷️ Applying metadata: [{tag}]")
                        final_path = await apply_metadata(
                            path, tag, clean_file,
                            season=details['season'] if details['season'] != 'N/A' else None,
                            episode=details['episode'] if details['episode'] != 'N/A' else None,
                            quality=details['quality']
                        )
                        smart_name = display_name
                        if details['season'] != 'N/A' and details['episode'] != 'N/A':
                            smart_name += f" S{details['season']} Ep{details['episode']}"
                        elif details['episode'] != 'N/A':
                            smart_name += f" Ep{details['episode']}"
                        if details['quality'] and details['quality'] != 'Unknown':
                            qual_short = re.search(r'(\d{3,4})', str(details['quality']))
                            if qual_short:
                                smart_name += f" {qual_short.group(1)}p"
                        upload_filename = f"[{tag}] {smart_name}"

                if not upload_filename.lower().endswith('.mp4'):
                    for ext in ['.mkv', '.avi', '.webm', '.mov', '.wmv', '.flv']:
                        if upload_filename.lower().endswith(ext):
                            upload_filename = upload_filename[:-len(ext)]
                            break
                    upload_filename = upload_filename + '.mp4'

                # Per-anime rename template (set with /set_rename) wins
                # over the default filename for this anime.
                rename_template = anime_rename(anime_slug, user_id=self.task.user_id)
                if rename_template:
                    rendered = apply_rename_template(
                        rename_template, display_name,
                        details['season'], details['episode'],
                        details['quality'], details['language'],
                    )
                    if rendered:
                        upload_filename = rendered

                cap = make_caption(anime, path, sz, dur, cid, clean_file)

                user_msg = None
                if channel_only:
                    print(f"   📤 Channel-only: skipping DM for {upload_filename[:50]}...")
                    if not user_channels:
                        print("   ❌ Channel-only but no channel matched, nothing to upload")
                        return False, None
                else:
                    print(f"   📤 DM upload: {upload_filename[:50]}...")
                    for attempt in range(3):
                        try:
                            user_msg = await self.c.send_video(
                                chat_id=cid,
                                video=final_path,
                                caption=font(cap),
                                file_name=upload_filename,
                                duration=dur,
                                width=w,
                                height=h,
                                thumb=thumb,
                                supports_streaming=True,
                                progress=self.prog
                            )
                            self.dm_done = True
                            print(f"   ✅ DM upload success!")
                            break
                        except FloodWait as e:
                            print(f"   ⏳ FloodWait: {e.value}s")
                            await asyncio.sleep(e.value + 1)
                        except Exception as e:
                            print(f"   ❌ DM attempt {attempt + 1} failed: {e}")
                            if attempt == 2:
                                return False, None
                            await asyncio.sleep(3)

                    if not user_msg:
                        return False, None

                for ch in user_channels:
                    try:
                        ok = await self._upload_to_channel(
                            original_path=path,
                            meta_path=final_path,
                            channel_info=ch,
                            anime_name=display_name,
                            clean_filename=clean_file,
                            dur=dur, w=w, h=h,
                            user_id=cid,
                            user_message=user_msg,
                            thumb=thumb,
                        )
                        if ok is True:
                            self.channel_completed += 1
                            self.task.channel_uploaded = True
                        elif ok is False:
                            return False, None
                    except Exception as e:
                        print(f"   ❌ Channel upload error: {e}")
                        traceback.print_exc()
                        return False, None

                if self.channel_total > 0 and self.channel_completed >= self.channel_total:
                    self.channel_done = True

                # Never delete the persistent per-anime thumbnail
                # (/set_thumb file): the old code deleted it after the
                # first upload, so later episodes had no thumb and the
                # video-frame fallback sometimes failed too — thumbnail
                # "gayab". Only temp thumbs (auto_/dl_ files) are removed.
                _persistent_thumb = _is_persistent_thumb(thumb, thumb_id, anime_slug, cid)
                if thumb and os.path.exists(thumb) and not _persistent_thumb:
                    try:
                        os.remove(thumb)
                    except:
                        pass

                if final_path and final_path != path and os.path.exists(final_path):
                    try:
                        os.remove(final_path)
                    except:
                        pass

                return True, user_msg

            except Exception as e:
                print(f"   ❌ Upload Error: {e}")
                traceback.print_exc()
                return False, None




    async def upload_all(self):
        files = [f for f in self.task.files if validate_file(f)[0]]
        if not files:
            print(f"⚠️ No valid files to upload")
            return

        def get_sort_key(filepath):
            fname = os.path.basename(filepath).lower()
            if '360' in fname:
                quality_order = 1
            elif '480' in fname:
                quality_order = 2
            elif '720' in fname:
                quality_order = 3
            elif '1080' in fname:
                quality_order = 4
            else:
                quality_order = 5

            ep_match = re.search(r'[es](\d+)', fname, re.I)
            episode_num = int(ep_match.group(1)) if ep_match else 0

            part_match = re.search(r'part(\d+)', fname, re.I)
            part_num = int(part_match.group(1)) if part_match else 0

            return (episode_num, quality_order, part_num)

        files = sorted(files, key=get_sort_key)
        self.total = len(files)

        unique_subs = {}
        for sub in self.task.subscribers:
            uid = sub['user_id']
            if uid not in unique_subs:
                unique_subs[uid] = sub

        unique_subscribers = list(unique_subs.values())
        print(f"📤 Upload: {len(files)} files → {len(unique_subscribers)} users")

        for i, filepath in enumerate(files, 1):
            self.num = i

            if self.task.cancelled:
                print(f"⚠️ Upload cancelled, skipping remaining files")
                break

            display_name = clean_anime_name(os.path.basename(filepath))
            if not display_name or display_name in ["Unknown", ""]:
                display_name = clean_anime_name(self.task.series_name)

            for sub in unique_subscribers:
                uid, cid = sub['user_id'], sub['chat_id']
                thumb = None
                # Per-anime thumbnail (set with /set_thumb) wins — the
                # SUBSCRIBER's own thumb, not the requester's.
                anime_slug = normalize_slug(display_name) or normalize_slug(self.task.series_name)
                per_anime_thumb, anime_slug = _resolve_thumb_for_upload(
                    display_name, self.task, uid)
                if per_anime_thumb:
                    thumb = per_anime_thumb
                elif uid in db.get('thumbnails', {}) and db['thumbnails'][uid]:
                    thumb = smart_thumb_match(display_name, db['thumbnails'][uid])
                    if not thumb:
                        thumb = smart_thumb_match(self.task.series_name, db['thumbnails'][uid])

                    if thumb and 'thumb_last_used' in db:
                        if uid not in db['thumb_last_used']:
                            db['thumb_last_used'][uid] = {}
                        for tname, tid in db['thumbnails'][uid].items():
                            if tid == thumb:
                                db['thumb_last_used'][uid][tname] = time.time()
                                save_db()
                                break

                self.start = None
                self.last = 0

                success, user_msg = await self.upload_to_user(cid, filepath, display_name, thumb)
                if success:
                    print(f"   ✅ File {i}/{self.total} → user {uid}")
                else:
                    print(f"   ❌ File {i}/{self.total} failed for {uid}")

                await asyncio.sleep(2)

        print(f"✅ Upload complete: {len(files)} files processed")
