"""Interactive per-anime commands (user spec, 4 Dec 2026).

/anime <name>        — fuzzy search, pick a source (Toono / RareAnimes /
                       AnimeSalt), pick season, pick episode/range,
                       download with Toono -> RareAnimes -> AnimeSalt
                       fallback (owner gets a DM when Toono errors).
/set_channel <id> <anime name> — channel for that anime.
/set_thumb <anime name>        — wait for an image, save as the anime thumb.
/set_monitor <anime name>      — monitor the anime on all 3 sites.
/set_rename <anime name>       — wait for a rename template, save it.

Every screen: rotating anime photo + BOLD Gearscript heading +
<blockquote> body + nav buttons (Back DEFAULT + Close DANGER in ONE row;
Home/Help removed 5-6 Dec 2026, user asked). All text through font()
(Gearscript). Messages are short: one heading, one blockquote, buttons.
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
from bot.utils.commands import ALL_COMMANDS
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

# uid -> {'mode': 'anime'|'monitor', 'stage': 'source'|'pick'|'season'|'episodes',
#         'query', 'candidates', 'picked', 'title', 'slug', 'series_url',
#         'site', 'source', 'eps', 'seasons', 'season', 'time'}
anime_sessions = {}
# uid -> {'slug', 'name', 'time'}
user_waiting_thumb = {}
# uid -> {'slug', 'name', 'time'}
user_waiting_rename_template = {}


def _screen(heading, body):
    """BOLD Gearscript heading + blockquote body (HTML)."""
    return f"<b>{heading}</b>\n\n<blockquote>{body}</blockquote>"


def _nav_row():
    """The single nav row for /anime flow screens (6 Dec 2026, user asked).

    Back + Close in ONE row. Home/Help are NOT here — every inline nav
    block in this file must use this helper, never hand-build two rows.
    """
    return [
        default_btn(font("Back"), callback_data="anime_back"),
        danger_btn(font("Close"), callback_data="anime_close"),
    ]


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
        "Anime Downloader",
        "Good to see you again.\n\nFind an anime with /anime and grab its episodes.\nSee /help for everything else.",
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


async def _ask_source(c, chat_id, uid, note=None):
    """Source picker (7 Dec 2026, user asked): after /anime <name>,
    the user picks where to get it from — Toono, RareAnimes or
    AnimeSalt — before the normal season/episode flow."""
    sess = anime_sessions.get(uid)
    if not sess:
        return
    body = (
        f"Show: `{sess.get('query', '')}`\n\n"
        "Pick a source:"
    )
    if note:
        body += f"\n\n{note}"
    rows = [[
        primary_btn(font("Toono"), callback_data="anime_source:toono"),
        primary_btn(font("RareAnimes"), callback_data="anime_source:rareanimes"),
        primary_btn(font("AnimeSalt"), callback_data="anime_source:animesalt"),
    ]]
    rows.append(_nav_row())
    await send_screen(c, chat_id, font(_screen("Choose a Source", body)),
                      reply_markup=kb(rows))


async def _show_pick_list(c, chat_id, uid):
    """Candidate list for the session (already filtered to the chosen
    source by _apply_source)."""
    sess = anime_sessions.get(uid)
    if not sess:
        return
    cands = sess.get("candidates") or []
    rows = []
    for i, cand in enumerate(cands[:8]):
        label = cand["title"][:28]
        rows.append([primary_btn(font(label), callback_data=f"anime_pick:{i}")])
    text = font(_screen(
        "Choose an Anime",
        f"I found `{len(cands)}` results for `{sess.get('query', '')}`.\n\nChoose one:",
    ))
    await send_screen(c, chat_id, text, reply_markup=kb(rows + [_nav_row()]))


async def _apply_source(c, q, uid, site):
    """User tapped a source button — filter candidates to that site.

    Search rarely returns a candidate for every site (Toono search
    finds Toono, the slug guess adds AnimeSalt only when Toono missed
    it, RareAnimes never), so when the chosen site has no candidate
    yet, one is built lazily from the query slug and verified by
    fetching its episodes. If the source has nothing, the source
    screen comes back with a note instead of failing silently.
    """
    sess = anime_sessions.get(uid)
    if not sess or sess.get("stage") != "source":
        return
    sess["source"] = site
    cands = sess.get("candidates") or []
    mine = [cand for cand in cands if cand.get("site") == site]
    if not mine:
        slug = (cands[0]["slug"] if cands else normalize_slug(sess.get("query") or ""))
        if slug:
            url_for = {
                "toono": toono_series_url,
                "animesalt": animesalt_series_url,
                "rareanimes": rareanimes_series_url,
            }.get(site)
            if url_for:
                url = url_for(slug)
                try:
                    title, _ls, _latest, eps = await get_series_episodes(site, url)
                except Exception as e:
                    print(f"   ❌ Source check {site} error: {e}")
                    title, eps = None, []
                if title and eps:
                    mine = [{
                        "title": title,
                        "slug": slug,
                        "site": site,
                        "series_url": url,
                        "score": 1.0,
                    }]
    if not mine:
        sess["time"] = time.time()
        site_name = {"toono": "Toono", "rareanimes": "RareAnimes", "animesalt": "AnimeSalt"}.get(site, site)
        await _ask_source(c, q.message.chat.id, uid,
                          note=f"Nothing on {site_name} — pick another source.")
        return
    # From here the session only carries this source's candidates, so
    # the pick list, _pick_candidate and Back all index the same list.
    sess["candidates"] = mine
    sess["stage"] = "pick"
    sess["time"] = time.time()
    if len(mine) == 1 or mine[0]["score"] >= 0.85:
        await _pick_candidate(c, q.message, uid, 0)
        return
    await _show_pick_list(c, q.message.chat.id, uid)


async def _ask_season(c, chat_id, uid):
    sess = anime_sessions.get(uid)
    if not sess:
        return
    seasons = sess.get("seasons") or []
    season_text = ", ".join(f"`{s}`" for s in seasons) if seasons else "`1`"
    text = font(_screen(
        "Pick a Season",
        f"Show: `{sess['title']}`\n\n"
        f"Seasons here: {season_text}\n\n"
        "Tap one, or just type its number.",
    ))
    # Season buttons (tap instead of typing) — the text-input path kept
    # breaking, so buttons are the primary way now.
    rows = []
    for i in range(0, len(seasons), 3):
        rows.append([
            primary_btn(font(f"Season {s}"), callback_data=f"anime_season:{s}")
            for s in seasons[i:i + 3]
        ])
    rows.append(_nav_row())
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
        "Pick Episodes",
        f"Show: `{sess['title']}`\n"
        f"Season: `{season}`\n\n"
        f"You can get: {ep_range}\n\n"
        "Tap a range, or type a number or a range like `1 - 10`.",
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
    rows.append(_nav_row())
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
                f"Episodes for {sess['title']}, Season {season}: "
                f"type an episode number or a range like 1 - 10.",
            )
        except Exception as e:
            print(f"   ❌ Anime episodes plain-text fallback failed: {e}")


async def _pick_candidate(c, m, uid, idx):
    """User picked a search candidate — load its episodes, ask season."""
    sess = anime_sessions.get(uid)
    if not sess or sess.get("stage") != "pick":
        return await m.reply(font("This chat timed out. Send /anime to start over."))
    cands = sess.get("candidates") or []
    if idx < 0 or idx >= len(cands):
        return await m.reply(font("That choice did not work. Send /anime to start over."))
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
            "Nothing Found",
            f"I could not open the episodes for `{cand['title']}`.\n\nPlease try a different anime.",
        )), reply_markup=_nav_kb())
    sess["title"] = title
    sess["eps"] = eps
    sess["seasons"] = _seasons_from_eps(eps)
    sess["stage"] = "season"
    sess["time"] = time.time()
    await _ask_season(c, m.chat.id, uid)


async def _queue_anime_download(c, m, uid):
    """Season + episode range are set — ask where to send it first.

    Delivery choice (6 Dec 2026, user asked): instead of queueing
    straight away, the bot asks DM / Channel / Both. The request is
    stored in the pending store and the download only starts when the
    user taps one of the three buttons (see delivery.py).
    """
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
            "Nothing Found",
            f"I found no episodes `{start_ep} - {end_ep}` for `{title}` S`{season}`.",
        )), reply_markup=_nav_kb())

    from bot.utils.delivery_choice import choice_text, delivery_row, new_pending
    token = new_pending(uid, m.chat.id, "anime",
        title=title, slug=slug, season=season,
        start_ep=start_ep, end_ep=end_ep, eps=download_eps,
        missing=missing, site=sess.get("site") or "toono",
        series_url=sess["series_url"],
    )
    ep_text = f"`{start_ep} - {end_ep}`" if len(download_eps) > 1 else f"`{start_ep}`"
    detail = (
        f"Season: `{season}` • Episodes: {ep_text}\n"
        f"Found: `{len(download_eps)}` episode(s)"
    )
    if missing:
        detail += f"\nNot available: `{', '.join(map(str, missing))}`"
    await send_screen(
        c, m.chat.id, choice_text(title, detail),
        reply_markup=kb(delivery_row(token) + [_nav_row()]),
    )


async def _start_anime_download(c, chat_id, uid, pend, mode, channel):
    """A delivery choice was tapped — queue the download with that mode.

    mode: 'dm' | 'channel' | 'both'. channel is the resolved channel
    dict for channel/both (already verified), None for dm.
    """
    title = pend["title"]
    slug = pend["slug"]
    season = pend["season"]
    start_ep, end_ep = pend["start_ep"], pend["end_ep"]
    download_eps = pend["eps"]
    missing = pend.get("missing") or []
    st = Status(c, chat_id)
    try:
        await st.create(font(f"Getting `{title}` S`{season}`..."))
        if len(download_eps) == 1:
            s, ep, url = download_eps[0]
            task = Task(uid, chat_id, "episode", f"anime_{slug}_s{s}e{ep}", url)
            task.series_name = title
            task.series_slug = slug
            task.season = s
            task.episode = ep
            task.site_key = pend.get("site") or "toono"
            task.anime_flow = True
            # Delivery flags BEFORE queueing — a worker may pick the
            # task up the moment it is in the queue.
            task.delivery_mode = mode
            if channel:
                task.channel_only = (mode == "channel")
                task.anime_channel_id = channel["id"]
                task.channel_name = channel.get("name") or title
            else:
                task.channel_only = False
            ok, msg = add_to_queue("single", task, st)
            ep_text = f"`{ep}`"
        else:
            content_key = f"anime_{slug}_s{season}_{start_ep}_{end_ep}"
            task = Task(uid, chat_id, "batch", content_key, pend["series_url"])
            task.series_name = title
            task.series_slug = slug
            task.season = season
            task.site_key = pend.get("site") or "toono"
            task.anime_flow = True
            task.delivery_mode = mode
            if channel:
                task.channel_only = (mode == "channel")
                task.anime_channel_id = channel["id"]
                task.channel_name = channel.get("name") or title
            else:
                task.channel_only = False
            ok, msg = add_to_queue("batch", task, st, download_eps)
            ep_text = f"`{start_ep} - {end_ep}`"
    except Exception as e:
        print(f"   ❌ Anime queue error: {e}")
        traceback.print_exc()
        return await send_screen(c, chat_id, font(_screen(
            "Something Went Wrong",
            f"I could not add `{title}` to the queue.\n\n`{str(e)[:80]}`",
        )), reply_markup=_nav_kb())

    missing_msg = ""
    if missing:
        missing_msg = f"\n\nNot available: `{', '.join(map(str, missing))}`"
    if mode == "dm":
        dest = "Your DM"
    elif mode == "channel":
        dest = f"Channel: `{channel['id']}`"
    else:
        dest = f"Your DM and channel: `{channel['id']}`"
    text = font(_screen(
        "Added to Queue",
        f"Show: `{title}`\n"
        f"Season: `{season}` • Episodes: {ep_text}\n"
        f"Found: `{len(download_eps)}` episode(s){missing_msg}\n\n"
        f"Going to: {dest}\n\n"
        f"{msg}",
    ))
    await send_screen(c, chat_id, text, reply_markup=_nav_kb())


@bot.on_message(filters.command("anime"))
async def cmd_anime(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("You are banned."))
    if not await premium_check(m):
        return
    if not await cooldown_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Please use this command in a private chat."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Find an Anime",
            "Type the name of the anime.\n\nFor example: `/anime black clover`",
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
            "Nothing Found",
            f"No results for `{query}`.\n\nPlease check the spelling and try once more.",
        )), reply_markup=_nav_kb())

    anime_sessions[uid] = {
        "mode": "anime",
        "stage": "source",
        "query": query,
        "candidates": candidates,
        "time": time.time(),
    }

    # Source first (7 Dec 2026, user asked): Toono / RareAnimes /
    # AnimeSalt, then the normal pick -> season -> episode flow.
    await _ask_source(c, m.chat.id, uid)


@bot.on_message(filters.command("set_channel"))
async def cmd_set_channel(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("You are banned."))
    if not await premium_check(m):
        return
    if len(m.command) < 3:
        return await send_screen(c, m.chat.id, font(_screen(
            "Link a Channel",
            "Type it like this: `/set_channel -100123456789 anime name`\n\n"
            "For example: `/set_channel -100123456789 black clover`",
        )), reply_markup=_nav_kb())
    channel_id = _parse_channel_id(m.command[1])
    if channel_id is None:
        return await send_screen(c, m.chat.id, font(_screen(
            "Link a Channel",
            "The channel id has to be a number.\n\n"
            "For example: `/set_channel -100123456789 black clover`",
        )), reply_markup=_nav_kb())
    name = " ".join(m.command[2:]).strip()
    slug = normalize_slug(name)
    if not slug:
        return await m.reply(font("Please type an anime name."))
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
                "Bot Needs Admin Rights",
                f"Channel: `{channel_id}`\n\n"
                "The bot is in the channel, but it is not an admin, so it cannot post there.\n\n"
                "Please make it an admin first, then send this command again.",
            )), reply_markup=_nav_kb())
    except Exception as _e:
        return await send_screen(c, m.chat.id, font(_screen(
            "Cannot Open Channel",
            f"Channel: `{channel_id}`\n\n"
            "The bot is not in this channel, or the id is wrong.\n\n"
            "Please add the bot to the channel and make it an admin, then send this command again.",
        )), reply_markup=_nav_kb())
    set_anime_channel(slug, channel_id, name, set_by=uid)
    await send_screen(c, m.chat.id, font(_screen(
        "Channel Linked",
        f"Linked for `{name}`\n\n"
        f"Channel: `{channel_id}`\n\n"
        "New downloads for this anime will go there.",
    )), reply_markup=_nav_kb())


@bot.on_message(filters.command("set_thumb"))
async def cmd_set_thumb(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("You are banned."))
    if not await premium_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Please use this command in a private chat."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Add a Thumbnail",
            "Type it like this: `/set_thumb anime name`\n\n"
            "For example: `/set_thumb black clover`",
        )), reply_markup=_nav_kb())
    name = " ".join(m.command[1:]).strip()
    slug = normalize_slug(name)
    if not slug:
        return await m.reply(font("Please type an anime name."))
    user_waiting_thumb[uid] = {"slug": slug, "name": name, "time": time.time()}
    await send_screen(c, m.chat.id, font(_screen(
        "Add a Thumbnail",
        f"Anime: `{name}`\n\nNow send the image.",
    )), reply_markup=_nav_kb())


@bot.on_message(filters.command("set_monitor"))
async def cmd_set_monitor(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("You are banned."))
    if not await premium_check(m):
        return
    if not await cooldown_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Please use this command in a private chat."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Watch an Anime",
            "Type the anime name.\n\nFor example: `/set_monitor mob psycho`",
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
            "Nothing Found",
            f"No results for `{query}`.\n\nPlease check the spelling and try once more.",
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
        "Choose an Anime",
        f"I found `{len(candidates)}` results for `{query}`.\n\nChoose one to watch:",
    ))
    await send_screen(c, m.chat.id, text, reply_markup=kb(rows + [_nav_row()]))


async def _pick_monitor_candidate(c, m, uid, idx):
    """User picked a series to monitor — create the multi-source entry."""
    sess = anime_sessions.pop(uid, None)
    if not sess or sess.get("stage") != "pick":
        return await m.reply(font("This chat timed out. Send /set_monitor to start over."))
    cands = sess.get("candidates") or []
    if idx < 0 or idx >= len(cands):
        return await m.reply(font("That choice did not work. Send /set_monitor to start over."))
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
            "Nothing Found",
            f"I could not open the episodes for `{title}`.\n\nPlease try a different anime.",
        )), reply_markup=_nav_kb())

    key = f"multi_{slug}"
    intv = db.get("users", {}).get(uid, {}).get("interval", 3)
    for k, d in db.get("monitored", {}).items():
        if k == key and any(s.get("user_id") == uid for s in d.get("subscribers", [])):
            if d.get("paused"):
                # Was paused by /cancel all — running /set_monitor again
                # resumes it.
                d["paused"] = False
                save_db()
                return await send_screen(c, m.chat.id, font(_screen(
                    "Watching Again",
                    f"Show: `{title}`\n\nI will check for new episodes again.",
                )), reply_markup=_nav_kb())
            return await send_screen(c, m.chat.id, font(_screen(
                "Already Watching",
                f"Show: `{title}`\n\nYou are already watching it.",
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
        "Now Watching",
        f"Show: `{title}`\n"
        f"Latest: Season `{last_season or 1}` Ep `{latest_ep or 0}`\n\n"
        "I will check Toono, RareAnimes and AnimeSalt.\n"
        f"New episodes will go to: {dest}",
    )), reply_markup=_nav_kb())


@bot.on_message(filters.command("set_rename"))
async def cmd_set_rename(c, m):
    uid = m.from_user.id
    if is_banned(uid):
        return await m.reply(font("You are banned."))
    if not await premium_check(m):
        return
    if not _dm_only(m):
        return await m.reply(font("Please use this command in a private chat."))
    if len(m.command) < 2:
        return await send_screen(c, m.chat.id, font(_screen(
            "Set a New Name",
            "Type it like this: `/set_rename anime name`\n\n"
            "For example: `/set_rename black clover`",
        )), reply_markup=_nav_kb())
    name = " ".join(m.command[1:]).strip()
    slug = normalize_slug(name)
    if not slug:
        return await m.reply(font("Please type an anime name."))
    user_waiting_rename_template[uid] = {"slug": slug, "name": name, "time": time.time()}
    await send_screen(c, m.chat.id, font(_screen(
        "Set a New Name",
        f"Anime: `{name}`\n\n"
        "Send the new name text.\n\n"
        "You can use `{season}` `{episode}` `{quality}` `{audio}`.",
    )), reply_markup=_nav_kb())


@bot.on_callback_query(filters.regex(r"^anime_(pick|back|home|close|help|season|eps|source)"))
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
            if sess.get("stage") == "pick" and sess.get("mode") == "anime":
                # Back from the candidate list goes to the source
                # picker, not home — the source is part of this flow.
                sess["stage"] = "source"
                sess["time"] = time.time()
                try:
                    await q.message.delete()
                except Exception:
                    pass
                await _ask_source(c, q.message.chat.id, uid)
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
                try:
                    await q.message.delete()
                except Exception:
                    pass
                await _show_pick_list(c, q.message.chat.id, uid)
                return
            anime_sessions.pop(uid, None)
            try:
                await q.message.delete()
            except Exception:
                pass
            await _home_screen(c, q.message)
            return
        if data.startswith("anime_source:"):
            await q.answer()
            site = data.split(":", 1)[1]
            if site not in ("toono", "rareanimes", "animesalt"):
                return
            sess = anime_sessions.get(uid)
            if not sess:
                return
            try:
                await q.message.delete()
            except Exception:
                pass
            await _apply_source(c, q, uid, site)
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


@bot.on_message(filters.text & filters.private & ~filters.command(ALL_COMMANDS))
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
            return await m.reply(font("Time ran out. Send /set_rename to start over."))
        del user_waiting_rename_template[uid]
        if len(text) < 3 or "{episode}" not in text and "{season}" not in text:
            return await send_screen(c, m.chat.id, font(_screen(
                "Set a New Name",
                "Your text needs `{season}` or `{episode}` in it.\n\n"
                "For example:\n`[@ohk_shit] Name [S{season}E{episode}] [{quality}] [{audio}].mp4`",
            )), reply_markup=_nav_kb())
        set_anime_rename(wait["slug"], text, user_id=uid)
        return await send_screen(c, m.chat.id, font(_screen(
            "New Name Saved",
            f"Saved for `{wait['name']}`\n\n"
            f"Your text: `{text[:120]}`",
        )), reply_markup=_nav_kb())

    # /anime / /set_monitor multi-step flow.
    sess = anime_sessions.get(uid)
    if not sess:
        return
    if time.time() - sess.get("time", 0) > SESSION_TIMEOUT:
        anime_sessions.pop(uid, None)
        return await m.reply(font("Time ran out. Send /anime to start over."))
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
            return await m.reply(font("Please type a season number."))
        season = int(text)
        seasons = sess.get("seasons") or []
        if seasons and season not in seasons:
            return await m.reply(font(
                f"Season `{season}` is not here. You can pick: "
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
            return await m.reply(font("Please type a number or a range like `1 - 10`."))
        start_ep, end_ep = parsed
        if end_ep - start_ep + 1 > 25:
            return await m.reply(font("You can pick up to 25 episodes at a time."))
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
        return await m.reply(font("Time ran out. Send /set_thumb to start over."))
    del user_waiting_thumb[uid]
    try:
        photo = m.photo
        file_id = photo.file_id
        path = f"{THUMB_DIR}/anime_{uid}_{wait['slug']}.jpg"
        await c.download_media(file_id, file_name=path)
        if not (path and os.path.isfile(path)):
            return await m.reply(font("I could not save that image. Please try again."))
        set_anime_thumb(wait["slug"], file_id, path, wait["name"], user_id=uid)
        await send_screen(c, m.chat.id, font(_screen(
            "Thumbnail Saved",
            f"Saved for `{wait['name']}`.",
        )), reply_markup=_nav_kb())
    except Exception as e:
        print(f"   ❌ Thumb save error: {e}")
        traceback.print_exc()
        await m.reply(font("I could not save that image. Please try again."))
