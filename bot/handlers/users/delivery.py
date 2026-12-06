"""Delivery-choice callbacks: dl:dm|channel|both:<token> (6 Dec 2026).

The user picked where the anime goes. DM needs no checks. Channel and
Both need the user's OWN channel for that anime, and the bot must still
be an admin there — otherwise the bot says so and starts nothing.
"""

import traceback

from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.database import add_to_queue
from bot.handlers.users.anime import _nav_row, _start_anime_download
from bot.utils.buttons import kb
from bot.utils.delivery_choice import pop_pending, resolve_delivery_channel
from bot.utils.font import font


async def _edit_prompt(q, text, reply_markup=None):
    """Edit the choice prompt — text message or photo caption."""
    try:
        await q.message.edit_text(
            text, reply_markup=reply_markup, parse_mode=enums.ParseMode.HTML
        )
        return
    except Exception:
        pass
    try:
        await q.message.edit_caption(
            text, reply_markup=reply_markup, parse_mode=enums.ParseMode.HTML
        )
        return
    except Exception:
        pass
    try:
        await q.message.reply(
            text, reply_markup=reply_markup, parse_mode=enums.ParseMode.HTML
        )
    except Exception:
        pass


async def _show_choice_error(c, q, err):
    text = font(f"<b>Can't Send It There</b>\n\n<blockquote>{err}</blockquote>")
    await _edit_prompt(q, text, reply_markup=kb([_nav_row()]))


def _dest_text(mode, channel):
    if mode == "dm":
        return "Your DM"
    if mode == "channel":
        return f"Channel: `{channel['id']}`"
    return f"Your DM and channel: `{channel['id']}`"


async def _apply_mode(c, uid, task, mode, *names):
    """Set delivery flags on a task. Returns (channel, error_text)."""
    channel = None
    if mode in ("channel", "both"):
        channel, err = await resolve_delivery_channel(c, uid, *names)
        if err:
            return None, err
    task.delivery_mode = mode
    if channel:
        task.channel_only = (mode == "channel")
        task.anime_channel_id = channel["id"]
        task.channel_name = channel.get("name") or task.series_name
    else:
        task.channel_only = False
    return channel, None


async def _confirm_anime(c, q, pend, mode):
    uid = q.from_user.id
    channel = None
    if mode in ("channel", "both"):
        channel, err = await resolve_delivery_channel(
            c, uid, pend.get("slug"), pend.get("title")
        )
        if err:
            return await _show_choice_error(c, q, err)
    try:
        await q.message.delete()
    except Exception:
        pass
    await _start_anime_download(c, pend["chat_id"], uid, pend, mode, channel)


async def _confirm_url(c, q, pend, mode):
    uid = q.from_user.id
    task = pend["task"]
    st = pend["st"]
    msg = pend["msg"]
    channel, err = await _apply_mode(
        c, uid, task, mode, getattr(task, "series_slug", None),
        getattr(task, "series_name", None),
    )
    if err:
        return await _show_choice_error(c, q, err)
    ok, queue_msg = add_to_queue("single", task, st)
    dest = _dest_text(mode, channel)
    await msg.edit(font(
        "<b>Added to Queue</b>\n\n"
        f"<blockquote>Show: `{task.series_name}`\n\n"
        f"Going to: {dest}\n\n"
        f"{queue_msg}</blockquote>"
    ), parse_mode=enums.ParseMode.HTML)


async def _confirm_batch(c, q, pend, mode):
    uid = q.from_user.id
    task = pend["task"]
    st = pend["st"]
    msg = pend["msg"]
    download_eps = pend["episodes"]
    channel, err = await _apply_mode(
        c, uid, task, mode, pend.get("series_slug"), pend.get("title"),
    )
    if err:
        return await _show_choice_error(c, q, err)
    ok, queue_msg = add_to_queue("batch", task, st, download_eps)
    dest = _dest_text(mode, channel)
    await msg.edit(font(
        "<b>Your Batch Is in the Queue</b>\n\n"
        f"<blockquote>Show: `{task.series_name}`\n"
        f"Season `{pend.get('season')}` • Episodes "
        f"`{pend.get('start_ep')} - {pend.get('end_ep')}`\n"
        f"Found: `{len(download_eps)}` episode(s)\n\n"
        f"Going to: {dest}\n\n"
        f"{queue_msg}</blockquote>"
    ), parse_mode=enums.ParseMode.HTML)


@bot.on_callback_query(filters.regex(r"^dl:(dm|channel|both):"))
async def delivery_callback(c, q):
    uid = q.from_user.id
    try:
        _, mode, token = q.data.split(":", 2)
    except (TypeError, ValueError):
        return await q.answer()
    pend = pop_pending(token, uid)
    if not pend:
        await q.answer()
        await _edit_prompt(
            q,
            font("<b>Too Late</b>\n\n<blockquote>This choice is too old. "
                 "Please send the request again.</blockquote>"),
            reply_markup=kb([_nav_row()]),
        )
        return
    await q.answer()
    kind = pend.get("kind")
    try:
        if kind == "anime":
            await _confirm_anime(c, q, pend, mode)
        elif kind == "url":
            await _confirm_url(c, q, pend, mode)
        elif kind == "batch":
            await _confirm_batch(c, q, pend, mode)
    except Exception as e:
        print(f"   ❌ Delivery choice error: {e}")
        traceback.print_exc()
        try:
            await q.answer(
                font("Something went wrong. Please try again."), show_alert=True
            )
        except Exception:
            pass
