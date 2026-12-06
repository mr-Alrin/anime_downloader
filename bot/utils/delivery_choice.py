"""Delivery choice: DM / Channel / Both (6 Dec 2026, user asked).

When a user asks for an anime — /anime flow, a direct link, or /batch —
the bot asks WHERE to send it before starting the download, instead of
guessing. Three buttons: DM, Channel, Both.

- DM: the file goes to the user's DM only, even if a channel is set.
- Channel: the file goes to the user's OWN set channel for that anime.
  No channel set -> the bot says so and starts nothing. Bot no longer
  an admin in that channel -> the bot says so and starts nothing.
- Both: the file goes to the channel AND to the user's DM (one download,
  the DM copy is sent from the downloaded file / stored file_id).

Monitor tasks never ask — they keep going to the subscriber's set
channel automatically. /l0 leech never asks either (DM only).

The pending request lives in memory only, keyed by a short token, and
expires after CHOICE_TIMEOUT seconds. callback_data is
`dl:<mode>:<token>` (mode = dm | channel | both).
"""

import time
import uuid

from bot.utils.anime_settings import resolve_anime_channel
from bot.utils.buttons import danger_btn, kb, primary_btn, success_btn
from bot.utils.font import font

CHOICE_TIMEOUT = 180

# token -> {"uid", "chat_id", "kind", "time", ...payload}
pending_deliveries = {}


def _prune_expired(now=None):
    now = now if now is not None else time.time()
    for tok, p in list(pending_deliveries.items()):
        if now - p.get("time", 0) > CHOICE_TIMEOUT:
            pending_deliveries.pop(tok, None)
            task = p.get("task")
            if task is not None:
                try:
                    task.cleanup()
                except Exception:
                    pass


def new_pending(uid, chat_id, kind, **payload):
    """Store a pending delivery request, return its short token."""
    _prune_expired()
    token = uuid.uuid4().hex[:10]
    pending_deliveries[token] = {
        "uid": uid,
        "chat_id": chat_id,
        "kind": kind,
        "time": time.time(),
        **payload,
    }
    return token


def pop_pending(token, uid):
    """Take a pending request out; None if missing, not yours, or too old."""
    p = pending_deliveries.pop(token, None)
    if not p:
        return None
    if p.get("uid") != uid:
        return None
    if time.time() - p.get("time", 0) > CHOICE_TIMEOUT:
        task = p.get("task")
        if task is not None:
            try:
                task.cleanup()
            except Exception:
                pass
        return None
    return p


def delivery_row(token):
    """The three choice buttons, one per row, stacked (6 Dec 2026, user asked).

    Row 1: DM — green (SUCCESS). Row 2: Channel — blue (PRIMARY).
    Row 3: Both — red (DANGER). callback_data stays `dl:<mode>:<token>`.
    """
    return [
        [success_btn(font("DM"), callback_data=f"dl:dm:{token}")],
        [primary_btn(font("Channel"), callback_data=f"dl:channel:{token}")],
        [danger_btn(font("Both"), callback_data=f"dl:both:{token}")],
    ]


def delivery_kb(token):
    """The three choice buttons, stacked one per row."""
    return kb(delivery_row(token))


def choice_text(title, detail=""):
    """Simple words, same style as the rest of the bot."""
    detail_line = f"\n{detail}" if detail else ""
    return font(
        "<b>Where Should I Send It?</b>\n\n"
        f"<blockquote>Show: `{title}`{detail_line}\n\n"
        "Tap one:</blockquote>"
    )


async def check_channel_admin(c, channel_id):
    """True if the bot is still an admin in that channel."""
    try:
        me = await c.get_me()
        member = await c.get_chat_member(channel_id, me.id)
        status = getattr(member, "status", None)
        status = getattr(status, "value", status) if status is not None else None
        return str(status).lower() in ("administrator", "owner", "creator")
    except Exception:
        return False


async def resolve_delivery_channel(c, uid, *names):
    """(channel_dict_or_None, error_text_or_None) for Channel/Both.

    The channel must be set for THIS user, and the bot must still be an
    admin there. Either check failing -> error text, start nothing.
    """
    names = [n for n in names if n]
    ch = resolve_anime_channel(*names, user_id=uid) if names else None
    if not ch:
        return None, (
            "No channel is set for this anime.\n\n"
            "Set one first with /set_channel, then try again."
        )
    if not await check_channel_admin(c, ch["id"]):
        return None, (
            "The bot is not an admin in that channel.\n\n"
            "Please make it an admin first, then try again."
        )
    return ch, None
