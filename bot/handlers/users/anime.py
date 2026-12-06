"""Interactive per-anime commands (user spec, 4 Dec 2026).

/anime <name>        — fuzzy search, pick season, pick episode/range,
                       download with Toono -> RareAnimes -> AnimeSalt
                       fallback (owner gets a DM when Toono errors).
/set_channel <id> <anime name> — channel for that anime.
/set_thumb <anime name>        — wait for an image, save as the anime thumb.
/set_monitor <anime name>      — monitor the anime on all 3 sites.
/set_rename <anime name>       — wait for a rename template, save it.

Every screen: rotating anime photo + BOLD Gearscript heading +
<blockquote> body + buttons (Back DEFAULT, Home PRIMARY, Help PRIMARY,
Close DANGER). All text through font() (Gearscript). Messages are short:
one heading, one blockquote, buttons.
"""

import os
import re
import time
import traceback

from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.config import THUMB_DIR
from bot.database import Task, add_to_queue, db, save_db
from bot.services.anime_search import (
    animesalt_series_url,
    find_episode,
    get_series_episodes,
    rareanimes_series_url,
    search_anime,
    toono_series_url,
)
from bot.utils import cooldown_check, is_banned, premium_check, update_cooldown
from bot.utils.anime_settings import (
    anime_channel,
    normalize_slug,
    set_anime_channel,
    set_anime_rename,
    set_anime_thumb,
)
from bot.utils.buttons import danger_btn, default_btn, kb, primary_btn
from bot.utils.font import font
from bot.utils.help_text import HELP_USER, get_help_buttons
from bot.utils.photos import send_screen
from bot.utils.status import Status

__all__ = [
    "anime_sessions",
    "user_waiting_thumb",
    "user_waiting_rename_template",
]

SESSION_TIMEOUT = 180
WAIT_TIMEOUT = 180

# uid -> {'mode': 'anime'|'monitor', 'stage': 'pick'|'season'|'episodes',
#         'query', 'candidates', 'picked', 'title', 'slug', 'series_url',
#         'site', 'eps', 'seasons', 'season', 'time'}
anime_sessions = {}
# uid -> {'slug', 'name', 'time'}
user_waiting_thumb = {}
# uid -> {'slug', 'name', 'time'}
user_waiting_rename_template = {}


def _screen(heading, body):
    """BOLD Gearscript heading + blockquote body (HTML)."""
    return f"<b>{heading}</b>\n\n<blockquote>{body}</blockquote>"


def _nav_kb(main_row=None, back=True, home=False, help_btn=False, close=True):
    # 5 Dec 2026, user asked: only Back + Close on these screens.
    # Home and Help removed (defaults off; callers can still opt in).
    # 6 Dec 2026, user asked: Back + Close in a SINGLE row, not two.
    rows = []
    if main_row:
        rows.append(main_row)
    nav = []
    if back:
        nav.append(default_btn(font("Back"), callback_data="anime_back"))
    if home:
        nav.append(primary_btn(font("Home"), callback_data="anime_home"))
    if help_btn:
        nav.append(primary_btn(font("Help"), callback_data="anime_help"))
    if close:
        nav.append(danger_btn(font("Close"), callback_data="anime_close"))
    if nav:
        rows.append(nav)
    return kb(rows)


async def _home_screen(c, m):
    text = font(_screen(
        "Anime Auto Downloader",
        "Welcome back.\n\nUse /anime to search and download.\nUse /help for all commands.",
    ))
    photo_msg = await send_screen(c, m.chat.id, text, reply_markup=get_help_buttons(m.from_user.id))
    return photo_msg


def _dm_only(m):
    # NOTE: ChatType is a real enum here — comparing to the string "private"
    # is always False, which wrongly rejected DM commands. Use the enum.
    return m.chat.type == enums.ChatType.PRIVATE


def _parse_channel_id(raw):
    try:
        cid = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return cid


def _seasons_from_eps(eps):
    return sorted({int(s) for s, _e, _u in eps or [] if s})


def _parse_episode_range(text):
    """'1-3' -> (1, 3); '5' -> (5, 5); '1 - 10' -> (1, 10). None if invalid."""
    if not text:
        return None
    text = text.strip().replace(" ", "")
    m = re.match(r"^(\d+)\s*-\s*(\d+)$", text)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (min(a, b), max(a, b))
    m = re.match(r"^(\d+)$", text)
    if m:
        n = int(m.group(1))
        return (n, n)
    m = re.match(r"^(?:ep|episode)\s*(\d+)$", text, re.I)
    if m:
        n = int(m.group(1))
        return (n, n)
    return None


async def _ask_season(c, chat_id, uid):
    sess = anime_sessions.get(uid)
    if not sess:
        return
    seasons = sess.get("seasons") or []
    season_text = ", ".join(f"`{s}`" for s in seasons) if seasons else "`1`"
    text = font(_screen(
        "Season",
        f"Anime: `{sess['title']}`\n\n"
        f"Seasons: {season_text}\n\n"
        "Tap a season, or send the number.",
    ))
    # Season buttons (tap instead of typing) — the text-input path kept
    # breaking, so buttons are the primary way now.
    rows = []
    for i in range(0, len(seasons), 3):
        rows.append([
            primary_btn(font(f"Season {s}"), callback_data=f"anime_season:{s}")
            for s in seasons[i:i + 3]
        ])
    rows.append([
        default_btn(font("Back"), callback_data="anime_back"),
        primary_btn(font("Home"), callback_data="anime_home"),
    ])
    rows.append([
        primary_btn(font("Help"), callback_data="anime_help"),
        danger_btn(font("Close"), callback_data="anime_close"),
    ])
    await send_screen(c, chat_id, text, reply_markup=kb(rows))


async def _ask_episodes(c, chat_id, uid):
    sess = anime_sessions.get(uid)
    if not sess:
        return
    season = sess.get("season")
    eps = [e for s, e, _u in sess.get("eps") or [] if int(s) == int(season)]
    lo = min(eps) if eps else 1
    hi = max(eps) if eps else 10
    ep_range = f"`{lo} - {hi}`"
    text = font(_screen(
        "Episodes",
        f"Anime: `{sess['title']}`\n"
        f"Season: `{season}`\n\n"
        f"Available: {ep_range}\n\n"
        "Tap a range, or send a number/range like `1 - 10`.",
    ))
    # Quick-pick buttons (all within the 25-episode cap) so the flow does
    # not depend on the text-input path.
    quick = [(f"Ep {lo}", lo, lo)]
    if hi - lo + 1 >= 5:
        quick.append((f"{lo}-{lo + 4}", lo, min(lo + 4, hi)))
    if hi - lo + 1 >= 10:
        quick.append((f"{lo}-{lo + 9}", lo, min(lo + 9, hi)))
    if hi - lo + 1 <= 25:
        quick.append((f"All {lo}-{hi}", lo, hi))
    rows = []
    for i in range(0, len(quick), 2):
        rows.append([
            primary_btn(font(label), callback_data=f"anime_eps:{a}-{b}")
            for label, a, b in quick[i:i + 2]
        ])
    rows.append([
        default_btn(font("Back"), callback_data="anime_back"),
        primary_btn(font("Home"), callback_data="anime_home"),
    ])
    rows.append([
        primary_btn(font("Help"), callback_data="anime_help"),
        danger_btn(font("Close"), callback_data="anime_close"),
    ])
    sent = await send_screen(c, chat_id, text, reply_markup=kb(rows))
    if sent is None:
        # send_screen already tried photo + text and both failed — the
        # episode prompt must not silently vanish, or the next number the
        # user sends gets eaten as an episode range. Last resort: plain
        # text, no parse mode, no buttons.
        print("   ⚠️ Anime episodes prompt failed to send; retrying as plain text")
        try:
            await c.send_message(
                chat_id,
                f"Episodes — {sess['title']} Season {season}: "
                f"send the episode number or range like 1 - 10.",
            )
        except Exception as e:
            print(f"   ❌ Anime episodes plain-text fallback failed: {e}")


async def _pick_candidate(c, m, uid, idx):
    """User picked a search candidate — load its episodes, ask season."""
    sess = anime_sessions.get(uid)
    if not sess or sess.get("stage") != "pick":
        return await m.reply(font("Session expired. Send /anime again."))
    cands = sess.get("candidates") or []
    if idx < 0 or idx >= len(cands):
        return await m.reply(font("Invalid pick. Send /anime again."))
    cand = cands[idx]
    sess["picked"] = cand
    sess["title"] = cand["title"]
    sess["slug"] = cand["slug"]
    sess["site"] = cand["site"]
    sess["series_url"] = cand["series_url"]
    try:
        title, last_season, latest_ep, eps = await get_series_episodes(
            cand["site"], cand["series_url"]
        )
    except Exception as e:
        print(f"   ❌ Anime pick load error: {e}")
        title, last_season, latest_ep, eps = None, None, None, []
    if not title or not eps:
        anime_sessions.pop(uid, None)
        return await send_screen(c, m.chat.id, font(_screen(
            "Not Found",
            f"Could not load episodes for `{cand['title']}`.\n\nTry another anime.",
        )), reply_markup=_nav_kb())
    sess["title"] = title
    sess["eps"] = eps
    sess["seasons"] = _seasons_from_eps(eps)
    sess["stage"] = "season"
    sess["time"] = time.time()
    await _ask_season(c, m.chat.id, uid)


async def _queue_anime_download(c, m, uid):
    """Season + episode range are set — queue the download(s)."""
    sess = anime_sessions.pop(uid, None)
    if not sess:
        return
    title = sess["title"]
    slug = sess["slug"]
    season = sess["season"]
    start_ep, end_ep = sess["start_ep"], sess["end_ep"]
    eps = sess.get("eps") or []

    download_eps = []
    missing = []
    for ep in range(start_ep, end_ep + 1):
        url = find_episode(eps, season, ep)
        if url:
            download_eps.append((season, ep, url))
        else:
            missing.append(ep)

    if not download_eps:
        return await send_screen(c, m.chat.id, font(_screen(
            "Not Found",
            f"No episodes `{start_ep} - {end_ep}` for `{title}` S`{season}`.",
        )), reply_markup=_nav_kb())

    channel = anime_channel(slug, user_id=uid)
    channel_only = bool(channel)
    st = Status(c, m.chat.id)
    try:
        await st.create(font(f"Downloading `{title}` S`{season}`..."))
        if len(download_eps) == 1:
            s, ep, url = download_eps[0]
            task = Task(uid, m.chat.id, "episode", f"anime_{slug}_s{s}e{ep}", url)
            task.series_name = title
            task.season = s
            task.episode = ep
            task.site_key = sess.get("site") or "toono"
            task.anime_flow = True
            task.channel_only = channel_only
            if channel:
                task.anime_channel_id = channel["id"]
                task.channel_name = channel.get("name") or title
            ok, msg = add_to_queue("single", task, st)
            ep_text = f"`{ep}`"
        else:
            content_key = f"anime_{slug}_s{season}_{start_ep}_{end_ep}"
            task = Task(uid, m.chat.id, "batch", content_key, sess["series_url"])
            task.series_name = title
            task.season = season
            task.site_key = sess.get("site") or "toono"
            task.anime_flow = True
            task.channel_only = channel_only
            if channel:
                task.anime_channel_id = channel["id"]
                task.channel_name = channel.get("name") or title
            ok, msg = add_to_queue("batch", task, st, download_eps)
            ep_text = f"`{start_ep} - {end_ep}`"
    except Exception as e:
        print(f"   ❌ Anime queue error: {e}")
        traceback.print_exc()
        return await send_screen(c, m.chat.id, font(_screen(
            "Error",
            f"Could not queue `{title}`.\n\n`{str(e)[:80]}`",
        )), reply_markup=_nav_kb())

    missing_msg = ""
    if missing:
        missing_msg = f"\n\nMissing: `{', '.join(map(str, missing))}`"
    dest = f"Channel: `{channel['id']}`" if channel else "DM"
    text = font(_screen(
        "Queued",
        f"Anime: `{title}`\n"
        f"Season: `{season}` • Episodes: {ep_text}\n"
        f"Found: `{len(download_eps)}` episode(s){missing_msg}\n\n"
        f"To: {dest}\n\n"
        f"{msg}",
    ))
    await send_screen(c, m.chat.id, text, reply_markup=_nav_kb())


@bot.on_message(filters.command("anime"))
async def cmd_anime(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("Banned"))
    if not await premium_check(m):
        return
    if not await cooldown_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Use this command in DM."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Anime Search",
            "Send the anime name.\n\nExample: `/anime black clover`",
        )), reply_markup=_nav_kb())

    query = " ".join(m.command[1:]).strip()
    update_cooldown(uid)
    try:
        candidates = await search_anime(query)
    except Exception as e:
        print(f"   ❌ Anime search error: {e}")
        candidates = []

    if not candidates:
        return await send_screen(c, m.chat.id, font(_screen(
            "Not Found",
            f"No match for `{query}`.\n\nCheck the spelling and try again.",
        )), reply_markup=_nav_kb())

    anime_sessions[uid] = {
        "mode": "anime",
        "stage": "pick",
        "query": query,
        "candidates": candidates,
        "time": time.time(),
    }

    # One clear winner — skip the pick step.
    if len(candidates) == 1 or candidates[0]["score"] >= 0.85:
        await _pick_candidate(c, m, uid, 0)
        return

    rows = []
    for i, cand in enumerate(candidates[:8]):
        label = cand["title"][:28]
        rows.append([primary_btn(font(label), callback_data=f"anime_pick:{i}")])
    text = font(_screen(
        "Pick Anime",
        f"Found `{len(candidates)}` matches for `{query}`.\n\nPick one:",
    ))
    await send_screen(c, m.chat.id, text, reply_markup=kb(rows + [
        [default_btn(font("Back"), callback_data="anime_back"),
         primary_btn(font("Home"), callback_data="anime_home")],
        [primary_btn(font("Help"), callback_data="anime_help"),
         danger_btn(font("Close"), callback_data="anime_close")],
    ]))


@bot.on_message(filters.command("set_channel"))
async def cmd_set_channel(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("Banned"))
    if not await premium_check(m):
        return
    if len(m.command) < 3:
        return await send_screen(c, m.chat.id, font(_screen(
            "Set Channel",
            "Use: `/set_channel -100123456789 anime name`\n\n"
            "Example: `/set_channel -100123456789 black clover`",
        )), reply_markup=_nav_kb())
    channel_id = _parse_channel_id(m.command[1])
    if channel_id is None:
        return await send_screen(c, m.chat.id, font(_screen(
            "Set Channel",
            "Channel id must be a number.\n\n"
            "Example: `/set_channel -100123456789 black clover`",
        )), reply_markup=_nav_kb())
    name = " ".join(m.command[2:]).strip()
    slug = normalize_slug(name)
    if not slug:
        return await m.reply(font("Send an anime name."))
    # 6 Dec 2026 — big bug found by user: /set_channel used to say
    # "CHANNEL SET" even when the bot was never added to the channel
    # (e.g. Ranma channel, no admin), so uploads silently fell back
    # to DM and the user had no idea why. Verify FIRST: the bot must
    # actually be an admin in that channel, otherwise refuse to save.
    try:
        _me = await c.get_me()
        _member = await c.get_chat_member(channel_id, _me.id)
        _status = getattr(_member, "status", None)
        _status = getattr(_status, "value", _status) if _status is not None else None
        if str(_status).lower() not in ("administrator", "owner", "creator"):
            return await send_screen(c, m.chat.id, font(_screen(
                "Bot Is Not Admin",
                f"Channel: `{channel_id}`\n\n"
                "Bot is in the channel but NOT an admin, so it cannot post there.\n\n"
                "Make the bot an admin first, then send this command again.",
            )), reply_markup=_nav_kb())
    except Exception as _e:
        return await send_screen(c, m.chat.id, font(_screen(
            "Cannot Reach Channel",
            f"Channel: `{channel_id}`\n\n"
            "Bot is not in this channel (or the ID is wrong).\n\n"
            "Add the bot to the channel and make it admin, then send this command again.",
        )), reply_markup=_nav_kb())
    set_anime_channel(slug, channel_id, name, set_by=uid)
    await send_screen(c, m.chat.id, font(_screen(
        "Channel Set",
        f"Channel set for `{name}`\n\n"
        f"Channel: `{channel_id}`\n\n"
        "Downloads for this anime go there.",
    )), reply_markup=_nav_kb())


@bot.on_message(filters.command("set_thumb"))
async def cmd_set_thumb(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("Banned"))
    if not await premium_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Use this command in DM."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Set Thumbnail",
            "Use: `/set_thumb anime name`\n\n"
            "Example: `/set_thumb black clover`",
        )), reply_markup=_nav_kb())
    name = " ".join(m.command[1:]).strip()
    slug = normalize_slug(name)
    if not slug:
        return await m.reply(font("Send an anime name."))
    user_waiting_thumb[uid] = {"slug": slug, "name": name, "time": time.time()}
    await send_screen(c, m.chat.id, font(_screen(
        "Set Thumbnail",
        f"Anime: `{name}`\n\nSend the image.",
    )), reply_markup=_nav_kb())


@bot.on_message(filters.command("set_monitor"))
async def cmd_set_monitor(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("Banned"))
    if not await premium_check(m):
        return
    if not await cooldown_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Use this command in DM."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Set Monitor",
            "Send the anime name.\n\nExample: `/set_monitor mob psycho`",
        )), reply_markup=_nav_kb())
    query = " ".join(m.command[1:]).strip()
    update_cooldown(uid)
    try:
        candidates = await search_anime(query)
    except Exception as e:
        print(f"   ❌ Monitor search error: {e}")
        candidates = []
    if not candidates:
        return await send_screen(c, m.chat.id, font(_screen(
            "Not Found",
            f"No match for `{query}`.\n\nCheck the spelling and try again.",
        )), reply_markup=_nav_kb())
    anime_sessions[uid] = {
        "mode": "monitor",
        "stage": "pick",
        "query": query,
        "candidates": candidates,
        "time": time.time(),
    }
    if len(candidates) == 1 or candidates[0]["score"] >= 0.85:
        await _pick_monitor_candidate(c, m, uid, 0)
        return
    rows = []
    for i, cand in enumerate(candidates[:8]):
        label = cand["title"][:28]
        rows.append([primary_btn(font(label), callback_data=f"anime_pick:{i}")])
    text = font(_screen(
        "Pick Anime",
        f"Found `{len(candidates)}` matches for `{query}`.\n\nPick one to monitor:",
    ))
    await send_screen(c, m.chat.id, text, reply_markup=kb(rows + [
        [default_btn(font("Back"), callback_data="anime_back"),
         primary_btn(font("Home"), callback_data="anime_home")],
        [primary_btn(font("Help"), callback_data="anime_help"),
         danger_btn(font("Close"), callback_data="anime_close")],
    ]))


async def _pick_monitor_candidate(c, m, uid, idx):
    """User picked a series to monitor — create the multi-source entry."""
    sess = anime_sessions.pop(uid, None)
    if not sess or sess.get("stage") != "pick":
        return await m.reply(font("Session expired. Send /set_monitor again."))
    cands = sess.get("candidates") or []
    if idx < 0 or idx >= len(cands):
        return await m.reply(font("Invalid pick. Send /set_monitor again."))
    cand = cands[idx]
    slug = cand["slug"]
    try:
        title, last_season, latest_ep, eps = await get_series_episodes(
            cand["site"], cand["series_url"]
        )
    except Exception as e:
        print(f"   ❌ Monitor pick load error: {e}")
        title, last_season, latest_ep, eps = None, None, None, []
    if not title:
        title = cand["title"]
    if not eps:
        return await send_screen(c, m.chat.id, font(_screen(
            "Not Found",
            f"Could not load episodes for `{title}`.\n\nTry another anime.",
        )), reply_markup=_nav_kb())

    key = f"multi_{slug}"
    intv = db.get("users", {}).get(uid, {}).get("interval", 3)
    for k, d in db.get("monitored", {}).items():
        if k == key and any(s.get("user_id") == uid for s in d.get("subscribers", [])):
            return await send_screen(c, m.chat.id, font(_screen(
                "Already Monitoring",
                f"Anime: `{title}`\n\nYou are already monitoring it.",
            )), reply_markup=_nav_kb())

    db["monitored"][key] = {
        "series_name": title,
        "slug": slug,
        "series_url": toono_series_url(slug),
        "monitor_url": toono_series_url(slug),
        "site_key": "multi",
        "sources": {
            "toono": toono_series_url(slug),
            "rareanimes": rareanimes_series_url(slug),
            "animesalt": animesalt_series_url(slug),
        },
        "last_episode": latest_ep or 0,
        "last_season": last_season or 1,
        "interval": intv,
        "last_check": 0,
        "subscribers": [{"user_id": uid, "chat_id": m.chat.id}],
    }
    save_db()
    channel = anime_channel(slug, user_id=uid)
    dest = f"Channel: `{channel['id']}`" if channel else "Your DM"
    await send_screen(c, m.chat.id, font(_screen(
        "Monitoring",
        f"Anime: `{title}`\n"
        f"Latest: Season `{last_season or 1}` Ep `{latest_ep or 0}`\n\n"
        "Watching Toono, RareAnimes and AnimeSalt.\n"
        f"New episodes go to: {dest}",
    )), reply_markup=_nav_kb())


@bot.on_message(filters.command("set_rename"))
async def cmd_set_rename(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("Banned"))
    if not await premium_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Use this command in DM."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Set Rename",
            "Use: `/set_rename anime name`\n\n"
            "Example: `/set_rename black clover`",
        )), reply_markup=_nav_kb())
    name = " ".join(m.command[1:]).strip()
    slug = normalize_slug(name)
    if not slug:
        return await m.reply(font("Send an anime name."))
    user_waiting_rename_template[uid] = {"slug": slug, "name": name, "time": time.time()}
    await send_screen(c, m.chat.id, font(_screen(
        "Set Rename",
        f"Anime: `{name}`\n\n"
        "Send the new rename text.\n\n"
        "Use `{season}` `{episode}` `{quality}` `{audio}`.",
    )), reply_markup=_nav_kb())


@bot.on_callback_query(filters.regex(r"^anime_(pick|back|home|close|help|season|eps)"))
async def anime_callback(c, q):
    uid = q.from_user.id
    data = q.data
    try:
        if data == "anime_close":
            try:
                await q.message.delete()
            except Exception:
                pass
            return await q.answer()
        if data == "anime_home":
            await q.answer()
            try:
                await q.message.delete()
            except Exception:
                pass
            await _home_screen(c, q.message)
            return
        if data == "anime_help":
            await q.answer()
            try:
                await q.message.edit_text(
                    font(HELP_USER),
                    reply_markup=get_help_buttons(uid),
                )
            except Exception:
                await q.message.reply(font(HELP_USER), reply_markup=get_help_buttons(uid))
            return
        if data == "anime_back":
            await q.answer()
            sess = anime_sessions.get(uid)
            if not sess:
                try:
                    await q.message.delete()
                except Exception:
                    pass
                await _home_screen(c, q.message)
                return
            if sess.get("stage") == "episodes":
                sess["stage"] = "season"
                sess["time"] = time.time()
                await _ask_season(c, q.message.chat.id, uid)
                try:
                    await q.message.delete()
                except Exception:
                    pass
                return
            if sess.get("stage") == "season":
                sess["stage"] = "pick"
                sess["time"] = time.time()
                cands = sess.get("candidates") or []
                rows = []
                for i, cand in enumerate(cands[:8]):
                    rows.append([primary_btn(font(cand["title"][:28]), callback_data=f"anime_pick:{i}")])
                try:
                    await q.message.delete()
                except Exception:
                    pass
                await send_screen(c, q.message.chat.id, font(_screen(
                    "Pick Anime",
                    f"Found `{len(cands)}` matches for `{sess.get('query', '')}`.\n\nPick one:",
                )), reply_markup=kb(rows + [
                    [default_btn(font("Back"), callback_data="anime_back"),
                     primary_btn(font("Home"), callback_data="anime_home")],
                    [primary_btn(font("Help"), callback_data="anime_help"),
                     danger_btn(font("Close"), callback_data="anime_close")],
                ]))
                return
            anime_sessions.pop(uid, None)
            try:
                await q.message.delete()
            except Exception:
                pass
            await _home_screen(c, q.message)
            return
        if data.startswith("anime_pick:"):
            await q.answer()
            try:
                idx = int(data.split(":", 1)[1])
            except (TypeError, ValueError):
                return
            sess = anime_sessions.get(uid)
            if not sess:
                return
            try:
                await q.message.delete()
            except Exception:
                pass
            if sess.get("mode") == "monitor":
                await _pick_monitor_candidate(c, q.message, uid, idx)
            else:
                await _pick_candidate(c, q.message, uid, idx)
            return
        if data.startswith("anime_season:"):
            await q.answer()
            try:
                season = int(data.split(":", 1)[1])
            except (TypeError, ValueError):
                return
            sess = anime_sessions.get(uid)
            if not sess or sess.get("stage") != "season":
                return
            seasons = sess.get("seasons") or []
            if seasons and season not in seasons:
                return
            sess["season"] = season
            sess["stage"] = "episodes"
            sess["time"] = time.time()
            print(f"   ✅ Season {season} picked (button), asking episodes")
            try:
                await q.message.delete()
            except Exception:
                pass
            await _ask_episodes(c, q.message.chat.id, uid)
            return
        if data.startswith("anime_eps:"):
            await q.answer()
            try:
                a, b = data.split(":", 1)[1].split("-", 1)
                start_ep, end_ep = int(a), int(b)
            except (TypeError, ValueError):
                return
            sess = anime_sessions.get(uid)
            if not sess or sess.get("stage") != "episodes":
                return
            if end_ep - start_ep + 1 > 25:
                return
            sess["start_ep"] = start_ep
            sess["end_ep"] = end_ep
            sess["time"] = time.time()
            print(f"   ✅ Episodes {start_ep}-{end_ep} picked (button), queueing download")
            try:
                await q.message.delete()
            except Exception:
                pass
            await _queue_anime_download(c, q.message, uid)
            return
    except Exception as e:
        print(f"   ❌ Anime callback error: {e}")
        traceback.print_exc()
    await q.answer()


@bot.on_message(filters.text & filters.private & ~filters.command([
    "start", "set", "batch", "list", "del", "time", "status", "gstatus",
    "cleanup", "thum", "seethum", "delthum", "setcaption", "seecaption",
    "delcaption", "ban", "unban", "seeban", "admin", "radmin", "seeadmin",
    "reset", "dashboard", "pm", "repm", "pmlist", "npcleanup",
    "backup", "update", "restore", "free", "unfree", "validate", "domain",
    "broadcast", "cleanupspace", "website", "cancel", "l0",
    "anime", "set_channel", "set_thumb", "set_monitor", "set_rename",
]))
async def anime_text_input(c, m):
    uid = m.from_user.id
    text = (m.text or "").strip()
    if not text:
        return

    # Rename template waiting state.
    if uid in user_waiting_rename_template:
        wait = user_waiting_rename_template[uid]
        if time.time() - wait["time"] > WAIT_TIMEOUT:
            del user_waiting_rename_template[uid]
            return await m.reply(font("Timeout. Send /set_rename again."))
        del user_waiting_rename_template[uid]
        if len(text) < 3 or "{episode}" not in text and "{season}" not in text:
            return await send_screen(c, m.chat.id, font(_screen(
                "Set Rename",
                "Template needs `{season}` or `{episode}`.\n\n"
                "Example:\n`[@ohk_shit] Name [S{season}E{episode}] [{quality}] [{audio}].mp4`",
            )), reply_markup=_nav_kb())
        set_anime_rename(wait["slug"], text, user_id=uid)
        return await send_screen(c, m.chat.id, font(_screen(
            "Rename Set",
            f"Set successfully for `{wait['name']}`\n\n"
            f"Template: `{text[:120]}`",
        )), reply_markup=_nav_kb())

    # /anime / /set_monitor multi-step flow.
    sess = anime_sessions.get(uid)
    if not sess:
        return
    if time.time() - sess.get("time", 0) > SESSION_TIMEOUT:
        anime_sessions.pop(uid, None)
        return await m.reply(font("Timeout. Send /anime again."))
    # Guard against the same message being processed twice (Telegram
    # redelivery, or two bot processes): "1" as season 1 must not also
    # be read as episode 1, or the episode prompt is skipped and the
    # download starts directly. Message ids are unique per chat, so a
    # repeat of the same id is always a duplicate, never a new answer.
    msg_id = getattr(m, "id", None)
    if msg_id is not None and sess.get("last_input_id") == msg_id:
        print(f"   ⚠️ Anime input: duplicate message id {msg_id} ignored (stage={sess.get('stage')!r})")
        return
    if msg_id is not None:
        sess["last_input_id"] = msg_id
    if sess.get("mode") == "monitor":
        return
    print(f"   🔍 Anime input: stage={sess.get('stage')!r} text={text!r} uid={uid}")
    if sess.get("stage") == "season":
        if not text.isdigit():
            return await m.reply(font("Send a season number."))
        season = int(text)
        seasons = sess.get("seasons") or []
        if seasons and season not in seasons:
            return await m.reply(font(
                f"Season `{season}` not found. Available: "
                + ", ".join(f"`{s}`" for s in seasons)
            ))
        sess["season"] = season
        sess["stage"] = "episodes"
        sess["time"] = time.time()
        print(f"   ✅ Season {season} picked, asking episodes (stage=episodes)")
        return await _ask_episodes(c, m.chat.id, uid)
    if sess.get("stage") == "episodes":
        print(f"   ✅ Episodes stage, parsing {text!r} as episode range")
        parsed = _parse_episode_range(text)
        if not parsed:
            return await m.reply(font("Send a number or range like `1 - 10`."))
        start_ep, end_ep = parsed
        if end_ep - start_ep + 1 > 25:
            return await m.reply(font("Max 25 episodes at once."))
        sess["start_ep"] = start_ep
        sess["end_ep"] = end_ep
        sess["time"] = time.time()
        return await _queue_anime_download(c, m, uid)


@bot.on_message(filters.photo & filters.private)
async def anime_photo_input(c, m):
    uid = m.from_user.id
    if uid not in user_waiting_thumb:
        return
    wait = user_waiting_thumb[uid]
    if time.time() - wait["time"] > WAIT_TIMEOUT:
        del user_waiting_thumb[uid]
        return await m.reply(font("Timeout. Send /set_thumb again."))
    del user_waiting_thumb[uid]
    try:
        photo = m.photo
        file_id = photo.file_id
        path = f"{THUMB_DIR}/anime_{uid}_{wait['slug']}.jpg"
        await c.download_media(file_id, file_name=path)
        if not (path and os.path.isfile(path)):
            return await m.reply(font("Could not save the image. Try again."))
        set_anime_thumb(wait["slug"], file_id, path, wait["name"], user_id=uid)
        await send_screen(c, m.chat.id, font(_screen(
            "Thumbnail Set",
            f"Image set for `{wait['name']}`.",
        )), reply_markup=_nav_kb())
    except Exception as e:
        print(f"   ❌ Thumb save error: {e}")
        traceback.print_exc()
        await m.reply(font("Could not save the image. Try again."))
