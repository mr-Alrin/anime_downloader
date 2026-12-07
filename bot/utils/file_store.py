"""File-store: reuse episodes already uploaded to a set channel.

When the bot uploads an episode to its anime's channel, the Telegram
``file_id`` of that channel message is saved here, keyed by
``slug | S<season>E<episode> | <quality>``. The next time anyone asks
for the same episode (the user, or another user), ``process_task``
checks this store FIRST:

- if the request is a batch for that anime's channel and the file is
  already in that channel, nothing is re-downloaded or re-posted —
  the episode counts as delivered from the store;
- if the request is a DM / single request, the stored file is sent
  with the ``file_id`` — Telegram serves it, no download, no upload.

The file itself lives on Telegram's servers (in the channel message);
the bot only stores the ``file_id``. If the channel message is
deleted, the entry is useless — a send with a dead ``file_id`` fails
and the bot falls back to downloading again (the entry is then
dropped so it is not retried forever).

Stored in ``db['file_store']`` (VPS ``database/`` folder, NOT in git),
so it survives bot restarts but not a fresh database.
"""

import time

from bot.database import db, save_db
from bot.utils.anime_settings import normalize_slug

QUALITY_ORDER = ["720p", "1080p", "480p", "360p"]


def _store():
    if "file_store" not in db or not isinstance(db["file_store"], dict):
        db["file_store"] = {}
    return db["file_store"]


def store_key(slug, season, episode, quality):
    slug = normalize_slug(slug)
    q = (quality or "").strip().lower()
    if q and not q.endswith("p"):
        q = q + "p"
    try:
        s = int(season)
    except (TypeError, ValueError):
        s = 0
    try:
        e = int(episode)
    except (TypeError, ValueError):
        e = 0
    return f"{slug}|s{s}e{e}|{q or 'any'}"


def save_file_entry(slug, season, episode, quality, file_id, channel_id,
                    message_id=None, size=None, anime_name=None):
    """Save a channel upload's file_id. Returns the key, or None."""
    if not file_id or not slug:
        return None
    key = store_key(slug, season, episode, quality)
    _store()[key] = {
        "file_id": file_id,
        "channel_id": int(channel_id) if channel_id else None,
        "message_id": message_id,
        "size": size,
        "anime": anime_name or slug,
        "season": season,
        "episode": episode,
        "quality": quality,
        "saved_at": int(time.time()),
    }
    save_db()
    print(f"   🗄️ File-store saved: {key}")
    return key


def lookup_file_entry(slug, season, episode, quality=None):
    """Best stored entry for this episode, or None.

    With a quality, that exact quality is tried first; otherwise (or
    if it misses) qualities are tried in 720p > 1080p > 480p > 360p
    order — 720p first, the decided quality for most anime here.
    """
    store = _store()
    if not store:
        return None
    tried = []
    if quality:
        tried.append(store_key(slug, season, episode, quality))
    for q in QUALITY_ORDER:
        k = store_key(slug, season, episode, q)
        if k not in tried:
            tried.append(k)
    for k in tried:
        entry = store.get(k)
        if isinstance(entry, dict) and entry.get("file_id"):
            entry = dict(entry)
            entry["key"] = k
            return entry
    return None


def lookup_file_entry_exact(slug, season, episode, quality):
    """Entry stored under exactly this quality key, or None.

    lookup_file_entry() falls back to other qualities when the asked
    one misses — right for serving a file, wrong for asking "is THIS
    quality already in the channel" (the top-up check must not mistake
    a stored 720p for a stored 360p).
    """
    key = store_key(slug, season, episode, quality)
    entry = _store().get(key)
    if isinstance(entry, dict) and entry.get("file_id"):
        entry = dict(entry)
        entry["key"] = key
        return entry
    return None


def episode_delivered_to_channel(slug, season, episode, channel_id):
    """True if ANY stored quality of this episode was uploaded to
    this channel (any quality counts — the episode IS there, even
    if only 360p arrived so far). Used by the monitor reconcile
    (7 Dec 2026) to tell "seen but never delivered" apart from
    "already in the channel"."""
    store = _store()
    if not store or not channel_id:
        return False
    try:
        s = int(season)
        e = int(episode)
        cid = int(channel_id)
    except (TypeError, ValueError):
        return False
    prefix = f"{normalize_slug(slug)}|s{s}e{e}|"
    for k, v in store.items():
        if not k.startswith(prefix):
            continue
        if isinstance(v, dict) and v.get("file_id") and v.get("channel_id") == cid:
            return True
    return False


def drop_file_entry(key):
    store = _store()
    if key in store:
        del store[key]
        save_db()
        print(f"   🗄️ File-store dropped dead entry: {key}")
