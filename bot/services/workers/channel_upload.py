import asyncio
import os
import re
import traceback

from pyrogram import enums
from pyrogram.errors import FloodWait

from bot.utils.anime_settings import anime_rename, apply_rename_template, normalize_slug
from bot.utils.font import font
from bot.utils.formatting import fmt_bytes, get_quality
from bot.utils.media import fmt_dur

QUALITY_PREFERENCE = ["720p", "1080p", "480p", "360p"]


def _norm_quality(q):
    if not q:
        return ""
    m = re.search(r"(\d{3,4})", str(q))
    return f"{m.group(1)}p" if m else ""


def channel_filename(series, season, episode, quality, language, rename_template=None):
    try:
        s = int(season)
    except (TypeError, ValueError):
        s = 0
    try:
        e = int(episode)
    except (TypeError, ValueError):
        e = 0
    q = _norm_quality(quality) or "720p"
    lang = (language or "Hindi").strip() or "Hindi"
    if lang.lower() in ("unknown", "detecting...", "detecting"):
        lang = "Hindi"
    lang = lang.split(",")[0].strip().capitalize()
    series = (series or "Unknown").strip()
    # Per-anime rename template (set with /set_rename) wins over the
    # default format. Placeholders: {season} {episode} {quality} {audio}.
    if rename_template:
        rendered = apply_rename_template(rename_template, series, s, e, q, lang)
        if rendered:
            return rendered
    return f"@ohk_shit {series}[S{s:02d}E{e:03d}][{q}] [{lang}].mp4"


def channel_caption(series, season, episode, quality, language, size_bytes=None, duration=None):
    """Channel caption — user's format (5 Dec 2026):

        Episode :- 08
        🗣 Language :- Hindi Dub
        🟡 Quality :- 2160p [4k]
        ━━━━━━━━━━━━━━━━━━━━━━━━
        powered by : @ohk_shit

    `@ohk_shit` must stay plain ASCII so Telegram renders it as a blue
    clickable mention — `font()` now protects @mentions from Gearscript
    conversion, and the caption is sent with parse_mode=HTML so
    <b>powered by</b> is actually bold. Size/duration are NOT in this
    format (the user dropped them); they are still shown in the video
    filename and in the batch/DM summary.
    """
    try:
        s = int(season)
    except (TypeError, ValueError):
        s = season
    try:
        e = int(episode)
    except (TypeError, ValueError):
        e = episode
    q = _norm_quality(quality) or "720p"
    q_label = f"{q} [4k]" if q == "2160p" else q
    lang = (language or "Hindi").strip() or "Hindi"
    if lang.lower() in ("unknown", "detecting...", "detecting"):
        lang = "Hindi"
    lang = lang.split(",")[0].strip().capitalize()
    if not lang.lower().endswith("dub"):
        lang = f"{lang} Dub"
    ep_str = f"{e:02d}" if isinstance(e, int) else str(e)
    return font(
        f"Episode :- {ep_str}\n"
        f"🗣 Language :- {lang}\n"
        f"🟡 Quality :- {q_label}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>powered by</b> : @ohk_shit"
    )


def _is_stuck_media_session_error(e):
    """True when Pyrogram's media-upload session never started.

    The media session for the upload DC can get stuck in STARTING (its TCP /
    proxy connect hangs) and `get_session` keeps returning that same stuck
    session, so every send fails with the 15s invoke timeout. Retrying the
    same send never helps — the stuck session must be discarded first.
    """
    msg = str(e)
    return "is not started" in msg and "SaveBigFilePart" in msg


class ChannelUploadMixin:
    async def _reset_stuck_media_sessions(self):
        """Discard media sessions stuck in STARTING so a fresh one is built.

        Returns how many sessions were discarded. A session stuck in STARTING
        cannot be restarted by `start()` (it early-returns), so we stop it and
        remove it from `client.media_sessions`; the next `send_video` then
        creates a brand-new session with a fresh connection.
        """
        client = getattr(self, "c", None)
        sessions = getattr(client, "media_sessions", None) or {}
        reset = 0
        for dc_id, sess in list(sessions.items()):
            try:
                state = getattr(sess, "_state", None)
                state_name = getattr(state, "name", str(state))
                started = getattr(sess, "is_started", None)
                is_started = started.is_set() if started is not None else None
            except Exception:
                continue
            if is_started is False and state_name == "STARTING":
                print(f"   🔄 Media session dc={dc_id} stuck in STARTING — discarding")
                try:
                    await asyncio.wait_for(sess.stop(), timeout=10)
                except Exception as e:
                    print(f"   ⚠️ stop() on stuck media session failed: {e}")
                try:
                    sessions.pop(dc_id, None)
                except Exception:
                    pass
                reset += 1
        return reset
    def _channel_preferred_file(self):
        cached = getattr(self, "_channel_preferred_cache", None)
        if cached is not None:
            return cached
        best = None
        best_rank = None
        for f in getattr(self.task, "files", []) or []:
            q = _norm_quality(get_quality(os.path.basename(f)))
            if not q:
                from bot.utils import get_real_quality
                q = _norm_quality(get_real_quality(f))
            if not q:
                continue
            rank = QUALITY_PREFERENCE.index(q) if q in QUALITY_PREFERENCE else 99
            if best_rank is None or rank < best_rank:
                best = f
                best_rank = rank
        self._channel_preferred_cache = best
        if best:
            print(f"   📌 Channel preferred file: {os.path.basename(best)}")
        return best

    async def _upload_to_channel(
        self, original_path, meta_path, channel_info,
        anime_name, clean_filename, dur, w, h, user_id, user_message,
        thumb=None,
    ):
        # All qualities go to the channel (5 Dec 2026, user asked): the
        # old code only sent the single "preferred" file (720p first) and
        # skipped 1080p/480p/360p, so the channel only ever got 720p
        # even when all qualities were downloaded. _upload_to_channel
        # is called once per downloaded file, so removing the skip is
        # all it takes — each quality is posted with its own caption
        # and its own file-store entry.
        quality = _norm_quality(self.current_quality)
        if not quality:
            quality = _norm_quality(get_quality(os.path.basename(original_path)))
        language = self.current_language or "Hindi"

        season = self.current_season
        episode = self.current_episode
        if season in (None, "N/A", "") or episode in (None, "N/A", ""):
            season = getattr(self.task, "season", None) or season
            episode = getattr(self.task, "episode", None) or episode
        if season in (None, "N/A", "") or episode in (None, "N/A", ""):
            print("   ❌ Channel: no season/episode, cannot build channel filename")
            return None

        series = (anime_name or getattr(self.task, "series_name", "") or "").strip()
        # Rename template belongs to the task REQUESTER (the channel
        # owner), not the DM recipient passed as user_id.
        rename_template = anime_rename(
            normalize_slug(series),
            user_id=getattr(self.task, "user_id", user_id),
        )
        fname = channel_filename(series, season, episode, quality, language, rename_template)
        # Size/duration come from the actual file being uploaded, so the
        # box caption never shows a literal {SZ} / {D}.
        _video_path = meta_path if meta_path and os.path.exists(meta_path) else original_path
        try:
            _size_bytes = os.path.getsize(_video_path) if _video_path and os.path.exists(_video_path) else None
        except Exception:
            _size_bytes = None
        cap = channel_caption(series, season, episode, quality, language, size_bytes=_size_bytes, duration=dur)

        # Per-anime thumbnail (set with /set_thumb) arrives as `thumb`.
        use_thumb = thumb
        if isinstance(channel_info, dict):
            chat_id = channel_info.get("id")
        else:
            chat_id = None
        if not chat_id:
            print("   ❌ Channel: no channel set for this anime")
            return False

        video_path = meta_path if meta_path and os.path.exists(meta_path) else original_path
        print(f"   📤 Channel upload: {fname} -> {chat_id}")

        for attempt in range(4):
            try:
                sent = await self.c.send_video(
                    chat_id=chat_id,
                    video=video_path,
                    caption=cap,
                    file_name=fname,
                    duration=dur,
                    width=w,
                    height=h,
                    thumb=use_thumb,
                    supports_streaming=True,
                    parse_mode=enums.ParseMode.HTML,
                )
                print(f"   ✅ Channel upload success: {fname}")
                # File-store (5 Dec 2026): save this channel message's
                # file_id so the next request for the same episode is
                # served from the store instead of re-downloading.
                try:
                    from bot.utils.file_store import save_file_entry
                    _vid = getattr(sent, "video", None)
                    _fid = getattr(_vid, "file_id", None) if _vid else None
                    if _fid:
                        save_file_entry(
                            series, season, episode, quality, _fid,
                            chat_id, message_id=getattr(sent, "id", None),
                            size=_size_bytes, anime_name=series,
                        )
                except Exception as _e:
                    print(f"   ⚠️ File-store save failed: {_e}")
                return True
            except FloodWait as e:
                print(f"   ⏳ Channel FloodWait: {e.value}s")
                await asyncio.sleep(e.value + 1)
            except Exception as e:
                print(f"   ❌ Channel attempt {attempt + 1} failed: {e}")
                if attempt == 3:
                    traceback.print_exc()
                    return False
                if _is_stuck_media_session_error(e):
                    # The media session is stuck in STARTING; the same send
                    # will keep failing until it is discarded. Drop it so a
                    # fresh session (new connection) is built, then retry.
                    n = await self._reset_stuck_media_sessions()
                    print(f"   🔄 Reset {n} stuck media session(s); retrying in 10s")
                    await asyncio.sleep(10)
                else:
                    await asyncio.sleep(3)
        return False
