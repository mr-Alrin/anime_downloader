"""Rotating anime photo pool for bot screens.

Same approach as the unzip bot: real 1920x1080 anime wallpapers in
assets/start_photos/ (never AI-generated), picked at random with no
immediate repeat per chat. If the folder is empty, fall back to the
waifu.pics API; if that fails too, return None (caller sends text).
"""

import glob
import os
import random

from bot.config import BASE_DIR
from pyrogram import enums

__all__ = ["get_screen_photo", "send_screen"]

START_PHOTOS_DIR = os.path.join(BASE_DIR, "assets", "start_photos")
WAIFU_API_URL = "https://api.waifu.pics/sfw/waifu"

_LAST_PHOTO = {}
_PHOTO_EXTS = ("*.jpg", "*.jpeg", "*.png", "*.webp")


def _local_photos():
    photos = []
    for ext in _PHOTO_EXTS:
        photos.extend(glob.glob(os.path.join(START_PHOTOS_DIR, ext)))
        photos.extend(glob.glob(os.path.join(START_PHOTOS_DIR, ext.upper())))
    return sorted(set(photos))


async def _api_photo():
    try:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.get(WAIFU_API_URL, timeout=5) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
                url = data.get("url")
                return url if isinstance(url, str) and url.startswith("http") else None
    except Exception:
        return None


async def get_screen_photo(chat_id):
    """Random screen photo: local rotation first, else waifu.pics API."""
    photos = _local_photos()
    if photos:
        last = _LAST_PHOTO.get(chat_id)
        choices = [p for p in photos if p != last] or photos
        picked = random.choice(choices)
        _LAST_PHOTO[chat_id] = picked
        return picked
    return await _api_photo()


async def send_screen(client, chat_id, caption, reply_markup=None, parse_mode=enums.ParseMode.HTML):
    """Send caption as a PHOTO message (rotating anime image).

    Falls back to a plain text message when no photo is available.
    Returns the sent message (or None).
    """
    photo = await get_screen_photo(chat_id)
    try:
        if photo:
            return await client.send_photo(
                chat_id, photo, caption=caption,
                reply_markup=reply_markup, parse_mode=parse_mode,
            )
    except Exception as e:
        print(f"   ⚠️ Screen photo failed ({e}); sending text")
    try:
        return await client.send_message(
            chat_id, caption, reply_markup=reply_markup, parse_mode=parse_mode
        )
    except Exception:
        return None
