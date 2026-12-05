"""Per-anime settings, keyed by normalized anime slug.

Reuses the existing db dicts (all keyed by slug — a string — while the
old per-user entries use int user ids, so the two never collide):
- db['channels'][slug]   = {'id': int, 'name': str, 'set_by': int}
- db['thumbnails'][slug] = {'file_id': str, 'path': str, 'name': str}
- db['rename_rules'][slug] = template string with {season} {episode}
  {quality} {audio} placeholders.

All access goes through these helpers so the key scheme lives in one
place. Per-anime settings OVERRIDE the global defaults; they never
replace them.
"""

import os
import re
import unicodedata

from bot.config import THUMB_DIR
from bot.database import db, save_db

__all__ = [
    "normalize_slug",
    "anime_channel",
    "resolve_anime_channel",
    "set_anime_channel",
    "anime_thumb_path",
    "set_anime_thumb",
    "anime_rename",
    "set_anime_rename",
    "apply_rename_template",
    "resolve_anime_settings",
]


def normalize_slug(name):
    """'Black Clover' -> 'black-clover'; 'Mob Psycho 100' -> 'mob-psycho-100'.

    Diacritics are folded first, so 'Naruto Shippūden' and
    'Naruto Shippuden' give the same slug. Without this, a channel set
    with /set_channel as 'Naruto Shippuden' never matched the monitor /
    finder title 'Naruto Shippūden — Hindi Watch/Download', and uploads
    fell back to DM instead of the channel.
    """
    if not name:
        return ""
    folded = unicodedata.normalize("NFKD", str(name))
    folded = "".join(c for c in folded if not unicodedata.combining(c))
    slug = re.sub(r"[^a-z0-9]+", "-", folded.strip().lower())
    return slug.strip("-")


def _slug_tokens(slug):
    return [t for t in (slug or "").split("-") if t]


def resolve_anime_channel(*names):
    """Find a set channel for any of the given series names.

    Tries, in order, for each name:
    1. exact normalized slug,
    2. slug with common suffixes stripped ('hindi-watch-download',
       'hindi-dubbed', 'hindi', 'watch-download', ...),
    3. first-two-token slug ('naruto-shippuden'),
    4. any stored channel whose slug shares the first two tokens.
    Returns {'id': int, 'name': str} or None.
    """
    channels = _channels()
    if not channels:
        return None
    suffixes = (
        "hindi-watch-download",
        "hindi-dubbed",
        "hindi",
        "watch-download",
        "watch",
        "download",
        "dubbed",
    )
    for name in names:
        if not name:
            continue
        slug = normalize_slug(name)
        if not slug:
            continue
        if slug in channels and isinstance(channels[slug], dict) and channels[slug].get("id"):
            return channels[slug]
        # Strip trailing suffix tokens one at a time.
        tokens = _slug_tokens(slug)
        for _ in range(len(tokens)):
            candidate = "-".join(tokens)
            if candidate in channels and isinstance(channels[candidate], dict) and channels[candidate].get("id"):
                return channels[candidate]
            if tokens and "-".join(tokens[-1:]) in suffixes:
                tokens = tokens[:-1]
                continue
            # Also try dropping a trailing suffix phrase.
            stripped = candidate
            for suf in suffixes:
                if stripped.endswith("-" + suf):
                    stripped = stripped[: -(len(suf) + 1)]
                    break
            if stripped != candidate:
                tokens = _slug_tokens(stripped)
                continue
            break
        # First-two-token fallback, e.g. 'naruto-shippuden'.
        tokens = _slug_tokens(slug)
        if len(tokens) >= 2:
            candidate = "-".join(tokens[:2])
            if candidate in channels and isinstance(channels[candidate], dict) and channels[candidate].get("id"):
                return channels[candidate]
            for stored_slug, entry in channels.items():
                if not isinstance(entry, dict) or not entry.get("id"):
                    continue
                if _slug_tokens(stored_slug)[:2] == tokens[:2]:
                    return entry
    return None


def anime_channel(slug):
    """{'id': int, 'name': str} for this anime, or None.

    Now goes through resolve_anime_channel, so a finder title like
    'Naruto Shippūden — Hindi Watch/Download' still finds the channel
    set as 'Naruto Shippuden'.
    """
    return resolve_anime_channel(slug)


def _channels():
    if "channels" not in db or not isinstance(db["channels"], dict):
        db["channels"] = {}
    return db["channels"]


def _thumbs():
    if "thumbnails" not in db or not isinstance(db["thumbnails"], dict):
        db["thumbnails"] = {}
    return db["thumbnails"]


def _renames():
    if "rename_rules" not in db or not isinstance(db["rename_rules"], dict):
        db["rename_rules"] = {}
    return db["rename_rules"]


def destination_display(task):
    """'Sent to' line for completion messages (6 Dec 2026, user asked).

    When the upload went to a set channel, show the channel NAME as a
    clickable link (t.me/c/<id>) instead of '1 users'; otherwise show
    the subscriber count as before.
    """
    ch_id = getattr(task, "anime_channel_id", None)
    ch_name = getattr(task, "channel_name", None)
    went_to_channel = bool(
        getattr(task, "channel_uploaded", False)
        or getattr(task, "channel_only", False)
    )
    if went_to_channel and ch_id:
        if not ch_name:
            ch = resolve_anime_channel(
                getattr(task, "series_name", None),
                getattr(task, "series_slug", None),
            )
            ch_name = ch.get("name") if ch else None
        cid = str(ch_id)
        if cid.startswith("-100"):
            cid = cid[4:]
        return f'<a href="https://t.me/c/{cid}">{ch_name or "Channel"}</a>'
    n = len(getattr(task, "subscribers", []) or [])
    return f"{n} user{'s' if n != 1 else ''}"


def set_anime_channel(slug, channel_id, name, set_by=None):
    slug = normalize_slug(slug)
    _channels()[slug] = {
        "id": int(channel_id),
        "name": (name or slug).strip(),
        "set_by": set_by,
    }
    save_db()
    return _channels()[slug]


def anime_thumb_path(slug):
    """Local thumbnail file for this anime, or None."""
    slug = normalize_slug(slug)
    path = os.path.join(THUMB_DIR, f"anime_{slug}.jpg")
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path
    entry = _thumbs().get(slug)
    if isinstance(entry, dict):
        p = entry.get("path")
        if p and os.path.isfile(p) and os.path.getsize(p) > 0:
            return p
    return None


def set_anime_thumb(slug, file_id, path, name):
    slug = normalize_slug(slug)
    _thumbs()[slug] = {
        "file_id": file_id,
        "path": path,
        "name": (name or slug).strip(),
    }
    save_db()
    return _thumbs()[slug]


def anime_rename(slug):
    """Rename template string for this anime, or None."""
    slug = normalize_slug(slug)
    template = _renames().get(slug)
    return template if isinstance(template, str) and template.strip() else None


def set_anime_rename(slug, template):
    slug = normalize_slug(slug)
    _renames()[slug] = template.strip()
    save_db()
    return _renames()[slug]


def apply_rename_template(template, series, season, episode, quality, audio):
    """Render a rename template, e.g. '[S{season}E{episode}] [{quality}]'.

    {season} / {episode} are plain numbers, {quality} like '720p',
    {audio} is the language (Hindi by default). Missing placeholders
    are left alone; a missing .mp4 extension is added.
    """
    if not template:
        return None
    try:
        s = str(int(season)) if str(season).strip().lstrip("-").isdigit() else str(season or "")
    except (TypeError, ValueError):
        s = str(season or "")
    try:
        e = str(int(episode)) if str(episode).strip().lstrip("-").isdigit() else str(episode or "")
    except (TypeError, ValueError):
        e = str(episode or "")
    q = (str(quality or "720p").strip() or "720p")
    q = re.sub(r"(\d{3,4}).*", r"\1p", q) if re.search(r"\d{3,4}", q) else q
    lang = (str(audio or "Hindi").strip() or "Hindi").split(",")[0].strip().capitalize()
    out = template
    out = out.replace("{season}", s).replace("{episode}", e)
    out = out.replace("{quality}", q).replace("{audio}", lang)
    out = out.replace("{series}", (series or "").strip())
    out = out.strip()
    if not out.lower().endswith(".mp4"):
        for ext in (".mkv", ".avi", ".webm", ".mov", ".wmv", ".flv"):
            if out.lower().endswith(ext):
                out = out[: -len(ext)]
                break
        out = out + ".mp4"
    return out


def resolve_anime_settings(series_name):
    """(slug, channel_dict_or_None, thumb_path_or_None, rename_or_None)."""
    slug = normalize_slug(series_name)
    return (
        slug,
        anime_channel(slug),
        anime_thumb_path(slug),
        anime_rename(slug),
    )
