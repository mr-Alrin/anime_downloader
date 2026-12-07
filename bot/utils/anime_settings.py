"""Per-anime settings, PER USER (6 Dec 2026).

Before 6 Dec 2026 these were GLOBAL by slug — one channel per anime
for the whole bot. The owner set a channel for Black Clover / Naruto /
Blue Box, and when a premium user requested the same anime the file
went to the OWNER's channel. Now every user has their own settings:

- db['user_channels'][str(uid)][slug]      = {'id': int, 'name': str, 'set_by': int}
- db['user_thumbnails'][str(uid)][slug]    = {'file_id': str, 'path': str, 'name': str}
- db['user_rename_rules'][str(uid)][slug]  = template string

Legacy global dicts (db['channels'], db['thumbnails'], db['rename_rules'])
are kept only as a safety net for the OWNER: on first helper access,
migrate_legacy_settings() moves the owner's legacy entries into his
own user dicts and clears the moved keys. A user who never set a
channel gets None (DM fallback) — NEVER the owner's channel.

NOTE: the legacy dicts are shared with two older per-user systems
that use the SAME dict names with int uid keys, and those are NOT
touched by the migration:
- db['thumbnails'][uid][name] = file_id  (generic custom thumbs,
  customize.py / smart_thumb_match) — values are {name: file_id}
  dicts, while per-anime entries are {file_id, path, name}.
- db['rename_rules'][uid] = [strip patterns] (rename.py /
  clean_unwanted_tags) — values are LISTS, while per-anime entries
  are template STRINGS. Migration only moves str values.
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
    "anime_thumb_file_id",
    "anime_thumb_entry_path",
    "persistent_thumb_paths",
    "set_anime_thumb",
    "anime_rename",
    "set_anime_rename",
    "apply_rename_template",
    "resolve_anime_settings",
    "migrate_legacy_settings",
]


# Runs once per process, on first helper access.
_migration_done = False


def _is_owner_uid(uid):
    """True when uid is the bot owner (db['owner_id'] from OWNER_ID)."""
    if uid is None:
        return False
    owner = db.get("owner_id")
    if owner is None:
        return False
    try:
        return int(uid) == int(owner)
    except (TypeError, ValueError):
        return False


def _user_channels():
    if "user_channels" not in db or not isinstance(db["user_channels"], dict):
        db["user_channels"] = {}
    return db["user_channels"]


def _user_thumbs():
    if "user_thumbnails" not in db or not isinstance(db["user_thumbnails"], dict):
        db["user_thumbnails"] = {}
    return db["user_thumbnails"]


def _user_renames():
    if "user_rename_rules" not in db or not isinstance(db["user_rename_rules"], dict):
        db["user_rename_rules"] = {}
    return db["user_rename_rules"]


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


def _per_user_dict(store, uid):
    """The per-user sub-dict for uid (str key), creating it if needed."""
    key = str(uid)
    if key not in store or not isinstance(store[key], dict):
        store[key] = {}
    return store[key]


def migrate_legacy_settings():
    """Move legacy GLOBAL per-anime settings into the OWNER's user dicts.

    Runs once per process (lazy, on first helper access). Only moves
    entries the owner set before 6 Dec 2026 — slug-keyed per-anime
    entries — and only where the owner has no entry for that slug yet.
    The older per-user systems sharing these dict names (generic
    thumbs under int uid keys, strip-rule lists under int uid keys)
    are left exactly where they are. If owner_id is None, skips
    entirely. After a successful move the legacy keys are cleared so
    they can never leak to another user.
    """
    global _migration_done
    if _migration_done:
        return
    _migration_done = True

    owner = db.get("owner_id")
    if owner is None:
        return
    owner_key = str(owner)

    moved = 0
    # Channels: slug -> {'id', 'name', ...}
    legacy = _channels()
    mine = _per_user_dict(_user_channels(), owner_key)
    for slug in list(legacy.keys()):
        entry = legacy.get(slug)
        if isinstance(entry, dict) and entry.get("id"):
            if slug not in mine:
                mine[slug] = entry
                moved += 1
            del legacy[slug]
    # Thumbnails: only per-anime entries {'file_id', 'path', 'name'}.
    # Generic custom thumbs ({name: file_id} under int uid keys) stay.
    legacy = _thumbs()
    mine = _per_user_dict(_user_thumbs(), owner_key)
    for key in list(legacy.keys()):
        entry = legacy.get(key)
        if (
            isinstance(entry, dict)
            and isinstance(entry.get("file_id"), str)
            and isinstance(entry.get("path"), str)
        ):
            slug = normalize_slug(key)
            if slug and slug not in mine:
                mine[slug] = entry
                moved += 1
            del legacy[key]
    # Rename templates: only str values (per-anime templates).
    # Per-user strip-rule LISTS under int uid keys stay.
    legacy = _renames()
    mine = _per_user_dict(_user_renames(), owner_key)
    for key in list(legacy.keys()):
        entry = legacy.get(key)
        if isinstance(entry, str) and entry.strip():
            slug = normalize_slug(key)
            if slug and slug not in mine:
                mine[slug] = entry
                moved += 1
            del legacy[key]
    if moved:
        save_db()
        print(f"   🔀 Migrated {moved} legacy per-anime setting(s) to owner {owner_key}")


def _ensure_migrated():
    if not _migration_done:
        migrate_legacy_settings()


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


# Language / dub words RareAnimes puts in its series titles and
# sometimes in slugs ("Naruto Shippuden All Season Hindi - Tamil –
# Telugu – Bengali – Malayalam"). Toono / AnimeSalt series pages are
# keyed by the bare slug ("naruto-shippuden"), so a slug built from
# the raw title 404s (7 Dec 2026: the Toono fallback used
# "naruto-shippuden-all-season-hindi" and got HTTP 404).
_LANG_WORDS = ("hindi", "tamil", "telugu", "bengali", "malayalam",
               "english", "dub", "dubbed", "sub", "subbed")


def clean_series_title(name):
    """Strip RareAnimes-style suffixes from a series title.

    "Naruto Shippuden All Season Hindi - Tamil – Telugu – Bengali –
    Malayalam" -> "Naruto Shippuden". Also handles "Season 10",
    " - Hindi Dubbed", and a trailing language word.
    """
    if not name:
        return ""
    # "All Season(s)" + the language list that follows it.
    name = re.split(r"\s+All\s+Seasons?\b", name, flags=re.I)[0]
    # "Season 10" / "Season 2" suffix.
    name = re.split(r"\s+Season\s+\d+", name, flags=re.I)[0]
    # " - Hindi", " – Tamil", " — Telugu" language list.
    name = re.split(r"\s+[-–—]\s+", name)[0]
    # Trailing language / dub words ("Naruto Hindi Dub").
    parts = name.strip().split()
    while parts and parts[-1].lower().rstrip(".,") in _LANG_WORDS:
        parts.pop()
    return " ".join(parts)


def clean_series_slug(slug):
    """Strip a RareAnimes-style suffix from an already-slugified slug.

    "naruto-shippuden-all-season-hindi" -> "naruto-shippuden".
    A clean slug is returned unchanged.
    """
    if not slug:
        return ""
    slug = re.split(r"-all-seasons?\b", slug, flags=re.I)[0]
    slug = re.split(r"-season-\d+", slug, flags=re.I)[0]
    parts = slug.split("-")
    while parts and parts[-1].lower() in _LANG_WORDS:
        parts.pop()
    return "-".join(parts)


def series_slug_from_title(name):
    """Clean series slug from a display title (suffixes stripped)."""
    return normalize_slug(clean_series_title(name))


def _slug_tokens(slug):
    return [t for t in (slug or "").split("-") if t]


def _find_channel_in(channels, names):
    """The old global search, now run against ONE user's channel dict.

    Tries, in order, for each name:
    1. exact normalized slug,
    2. slug with common suffixes stripped ('hindi-watch-download',
       'hindi-dubbed', 'hindi', 'watch-download', ...),
    3. first-two-token slug ('naruto-shippuden'),
    4. any stored channel whose slug shares the first two tokens.
    Returns {'id': int, 'name': str} or None.
    """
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


def resolve_anime_channel(*names, user_id=None):
    """Find a set channel for any of the given series names, for ONE user.

    Lookup order: the requester's own channels FIRST. If the requester
    is the owner, the (normally empty after migration) legacy global
    dict is also checked as a safety net. A non-owner who never set a
    channel gets None — never the owner's channel. user_id=None means
    "no requester known": legacy is checked (old behaviour) so a
    missed call site still works instead of silently dropping to DM.
    Returns {'id': int, 'name': str} or None.
    """
    _ensure_migrated()
    if user_id is not None:
        mine = _user_channels().get(str(user_id)) or {}
        found = _find_channel_in(mine, names)
        if found:
            return found
        if _is_owner_uid(user_id):
            return _find_channel_in(_channels(), names)
        return None
    return _find_channel_in(_channels(), names)


def anime_channel(slug, user_id=None):
    """{'id': int, 'name': str} for this anime, for this user, or None.

    Now goes through resolve_anime_channel, so a finder title like
    'Naruto Shippūden — Hindi Watch/Download' still finds the channel
    set as 'Naruto Shippuden'.
    """
    return resolve_anime_channel(slug, user_id=user_id)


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
                user_id=getattr(task, "user_id", None),
            )
            ch_name = ch.get("name") if ch else None
        cid = str(ch_id)
        if cid.startswith("-100"):
            cid = cid[4:]
        link = f'<a href="https://t.me/c/{cid}">{ch_name or "Channel"}</a>'
        if getattr(task, "delivery_mode", None) == "both":
            return f"your DM and {link}"
        return link
    n = len(getattr(task, "subscribers", []) or [])
    return f"{n} user{'s' if n != 1 else ''}"


def set_anime_channel(slug, channel_id, name, set_by=None):
    """Save a channel for an anime, under the user who set it."""
    slug = normalize_slug(slug)
    entry = {
        "id": int(channel_id),
        "name": (name or slug).strip(),
        "set_by": set_by,
    }
    if set_by is not None:
        store = _per_user_dict(_user_channels(), str(set_by))
    elif db.get("owner_id") is not None:
        store = _per_user_dict(_user_channels(), str(db["owner_id"]))
    else:
        store = _channels()
    store[slug] = entry
    save_db()
    return store[slug]


def anime_thumb_path(slug, user_id=None):
    """Local thumbnail file for this anime, for this user, or None.

    Per-user file (anime_<uid>_<slug>.jpg) first, then the per-user
    stored entry, then — owner only — the legacy anime_<slug>.jpg
    file / legacy entry as a safety net.
    """
    _ensure_migrated()
    slug = normalize_slug(slug)
    if user_id is not None:
        path = os.path.join(THUMB_DIR, f"anime_{user_id}_{slug}.jpg")
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
        entry = (_user_thumbs().get(str(user_id)) or {}).get(slug)
        if isinstance(entry, dict):
            p = entry.get("path")
            if p and os.path.isfile(p) and os.path.getsize(p) > 0:
                return p
        if not _is_owner_uid(user_id):
            return None
    # Owner safety net (or no requester known): legacy locations.
    path = os.path.join(THUMB_DIR, f"anime_{slug}.jpg")
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path
    entry = _thumbs().get(slug)
    if isinstance(entry, dict):
        p = entry.get("path")
        if p and os.path.isfile(p) and os.path.getsize(p) > 0:
            return p
    return None


def anime_thumb_file_id(slug, user_id=None):
    """Stored Telegram file_id for this anime's thumb, or None.

    7 Dec 2026: the thumbnail FILES on disk are gone (the old uploader
    deleted them after the first upload) while the db entries still
    hold valid file_ids. The uploader can re-download a file_id with
    download_media, so a missing file must not mean "no thumb".
    Per-user entry first, then — owner only — the legacy entry.
    """
    _ensure_migrated()
    slug = normalize_slug(slug)
    if user_id is not None:
        entry = (_user_thumbs().get(str(user_id)) or {}).get(slug)
        if isinstance(entry, dict) and entry.get("file_id"):
            return entry["file_id"]
        if not _is_owner_uid(user_id):
            return None
    entry = _thumbs().get(slug)
    if isinstance(entry, dict) and entry.get("file_id"):
        return entry["file_id"]
    return None


def anime_thumb_entry_path(slug, user_id=None):
    """Stored local path for this anime's thumb, or None.

    Returned even when the file is gone — it is the restore target
    when a thumb is re-downloaded from its file_id.
    """
    _ensure_migrated()
    slug = normalize_slug(slug)
    if user_id is not None:
        entry = (_user_thumbs().get(str(user_id)) or {}).get(slug)
        if isinstance(entry, dict) and entry.get("path"):
            return entry["path"]
        if not _is_owner_uid(user_id):
            return None
    entry = _thumbs().get(slug)
    if isinstance(entry, dict) and entry.get("path"):
        return entry["path"]
    return None


def persistent_thumb_paths():
    """Absolute paths of every persistent /set_thumb file, as a set.

    7 Dec 2026: auto_cleanup() deleted every file in THUMB_DIR older
    than FILE_CLEANUP_TIME (50s) — including these — so no /set_thumb
    ever survived long enough to be used. The cleanup must skip
    exactly these paths (temp auto_/dl_ thumbs are NOT in the set, so
    they are still cleaned). A file whose db entry was removed (e.g.
    /delthum) drops out of the set and is cleaned on the next cycle.
    """
    _ensure_migrated()
    out = set()
    for store in (_user_thumbs(), _thumbs()):
        for _key, val in (store or {}).items():
            if isinstance(val, dict) and val.get("path"):
                # Legacy per-anime entry: db['thumbnails'][slug] =
                # {'file_id', 'path', 'name'} (top level).
                out.add(os.path.abspath(val["path"]))
            elif isinstance(val, dict):
                # Per-user dict: db['user_thumbnails'][uid][slug] =
                # {'file_id', 'path', 'name'}. The /thum system shares
                # the legacy dict name with {name: file_id} values —
                # those are strings, not dicts, so they are skipped.
                for entry in val.values():
                    if isinstance(entry, dict) and entry.get("path"):
                        out.add(os.path.abspath(entry["path"]))
    return out


def set_anime_thumb(slug, file_id, path, name, user_id=None):
    """Save a thumbnail for an anime, under the user who set it."""
    slug = normalize_slug(slug)
    entry = {
        "file_id": file_id,
        "path": path,
        "name": (name or slug).strip(),
    }
    if user_id is not None:
        store = _per_user_dict(_user_thumbs(), str(user_id))
    elif db.get("owner_id") is not None:
        store = _per_user_dict(_user_thumbs(), str(db["owner_id"]))
    else:
        store = _thumbs()
    store[slug] = entry
    save_db()
    return store[slug]


def anime_rename(slug, user_id=None):
    """Rename template string for this anime, for this user, or None."""
    _ensure_migrated()
    slug = normalize_slug(slug)
    if user_id is not None:
        template = (_user_renames().get(str(user_id)) or {}).get(slug)
        if isinstance(template, str) and template.strip():
            return template
        if not _is_owner_uid(user_id):
            return None
    # Owner safety net (or no requester known): legacy global template.
    template = _renames().get(slug)
    return template if isinstance(template, str) and template.strip() else None


def set_anime_rename(slug, template, user_id=None):
    """Save a rename template for an anime, under the user who set it."""
    slug = normalize_slug(slug)
    if user_id is not None:
        store = _per_user_dict(_user_renames(), str(user_id))
    elif db.get("owner_id") is not None:
        store = _per_user_dict(_user_renames(), str(db["owner_id"]))
    else:
        store = _renames()
    store[slug] = template.strip()
    save_db()
    return store[slug]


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


def resolve_anime_settings(series_name, user_id=None):
    """(slug, channel_dict_or_None, thumb_path_or_None, rename_or_None)."""
    slug = normalize_slug(series_name)
    return (
        slug,
        anime_channel(slug, user_id=user_id),
        anime_thumb_path(slug, user_id=user_id),
        anime_rename(slug, user_id=user_id),
    )
