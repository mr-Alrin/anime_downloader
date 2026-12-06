"""Find an anime's links on all 3 sites (/links, user spec 6 Dec 2026).

/links <name> — fuzzy search, then show the Toono / AnimeSalt /
RareAnimes series links plus how to use them (the /batch format with
a real example built from the matched anime, and the two numbering
rules: Toono uses full episode numbers, RareAnimes uses season
episode numbers).

Same screen style as /anime: rotating photo + BOLD Gearscript heading
+ <blockquote> body + single-row [Back][Close] nav. All text through
font() (Gearscript). Messages are short: one heading, one blockquote,
buttons.
"""

import time

from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.services.anime_search import (
    animesalt_series_url,
    get_series_episodes,
    rareanimes_series_url,
    search_anime,
    toono_series_url,
)
from bot.services.scrapers.http import fetch_soup
from bot.utils import cooldown_check, is_banned, premium_check, update_cooldown
from bot.utils.buttons import danger_btn, default_btn, kb
from bot.utils.font import font
from bot.utils.photos import send_screen

__all__ = ["cmd_links"]


def _screen(heading, body):
    """BOLD Gearscript heading + blockquote body (HTML). Same as /anime."""
    return f"<b>{heading}</b>\n\n<blockquote>{body}</blockquote>"


def _nav_row():
    """Single nav row: Back + Close in ONE row (anime-bot exception).

    Uses the same anime_back / anime_close callbacks as /anime, so no
    new callback handler is needed: Back with no anime session just
    goes home, Close deletes the message.
    """
    return [
        default_btn(font("Back"), callback_data="anime_back"),
        danger_btn(font("Close"), callback_data="anime_close"),
    ]


def _nav_kb():
    return kb([_nav_row()])


def _dm_only(m):
    return m.chat.type == enums.ChatType.PRIVATE


async def _page_exists(url):
    """Light existence check: True when the page loads (GET, 200)."""
    try:
        soup = await fetch_soup(url, timeout=15)
        return soup is not None
    except Exception:
        return False


@bot.on_message(filters.command("links"))
async def cmd_links(c, m):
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
            "Find Anime Links",
            "Type the name of the anime.\n\nFor example: `/links naruto shippuden`",
        )), reply_markup=_nav_kb())

    query = " ".join(m.command[1:]).strip()
    update_cooldown(uid)
    try:
        candidates = await search_anime(query)
    except Exception as e:
        print(f"   ❌ Links search error: {e}")
        candidates = []

    best = None
    for cand in candidates:
        if cand.get("score", 0) >= 0.45:
            best = cand
            break
    if not best:
        return await send_screen(c, m.chat.id, font(_screen(
            "Nothing Found",
            f"No results for `{query}`.\n\nPlease check the spelling and try once more.",
        )), reply_markup=_nav_kb())

    title = best["title"]
    slug = best["slug"]
    toono_url = toono_series_url(slug)
    salt_url = animesalt_series_url(slug)
    rare_url = rareanimes_series_url(slug)

    # Toono's link is already verified — it came from Toono's own search
    # results (or a verified slug guess). The other two are built from
    # the slug, so check them with a quick GET before showing them.
    salt_ok = await _page_exists(salt_url)
    rare_ok = await _page_exists(rare_url)

    # Real example numbers for the /batch format: latest season/episode
    # on Toono for this anime. Falls back to a plain format sample.
    season = ep = None
    try:
        _t, last_season, latest_ep, _eps = await get_series_episodes(
            "toono", toono_url
        )
        if latest_ep:
            season, ep = last_season, latest_ep
    except Exception as e:
        print(f"   ⚠️ Links example lookup error: {e}")
    if season and ep:
        example = f"/batch {toono_url} S{season} Ep {ep}"
    else:
        example = f"/batch {toono_url} S1 Ep 1-3"

    lines = [f"`{title}`", ""]
    lines.append(f"Toono: <a href=\"{toono_url}\">{toono_url}</a>")
    if salt_ok:
        lines.append(f"AnimeSalt: <a href=\"{salt_url}\">{salt_url}</a>")
    else:
        lines.append("AnimeSalt has no link for this anime.")
    if rare_ok:
        lines.append(f"RareAnimes: <a href=\"{rare_url}\">{rare_url}</a>")
    else:
        lines.append("RareAnimes has no link for this anime.")
    lines.append("")
    lines.append("How to use:")
    lines.append(f"`{example}`")
    lines.append("Toono uses full episode numbers.")
    lines.append("RareAnimes uses season episode numbers.")

    await send_screen(c, m.chat.id, font(_screen(
        "Anime Links",
        "\n".join(lines),
    )), reply_markup=_nav_kb())
