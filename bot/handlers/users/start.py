from datetime import datetime

from pyrogram import filters

from bot.bot_instance import bot
from bot.config import COOLDOWN_TIME
from bot.database import db, save_db
from bot.utils import (
    get_help_buttons, get_start_buttons, get_premium_days_left,
    is_admin, is_owner, is_premium, role,
)
from bot.utils.font import font
from bot.utils.photos import send_screen


@bot.on_message(filters.command("start"))
async def cmd_start(c, m):
    uid = m.from_user.id
    name = m.from_user.first_name

    if uid not in db['users']:
        db['users'][uid] = {'joined': datetime.now().isoformat(), 'interval': 3}
        save_db()

    is_premium_user = is_premium(uid)
    keyboard = get_start_buttons()

    if is_owner(uid):
        premium_status = "👑 Owner (Lifetime)"
    elif is_admin(uid):
        premium_status = "⚔️ Admin (Lifetime)"
    elif is_premium_user:
        days_left = get_premium_days_left(uid)
        premium_status = f"💎 Premium ({days_left} days left)"
    else:
        premium_status = "🆓 Free User"

    if not is_premium_user:
        return await send_screen(c, m.chat.id, font(f"""
<b>Hi {name} 👋</b>

<blockquote>This bot is for premium users only. Please talk to the owner to get premium.</blockquote>
"""), reply_markup=keyboard)

    await send_screen(c, m.chat.id, font(f"""
<b>Hi {name}! 👋</b>

<blockquote>I find anime in Hindi and send it to you — in 360p, 720p and 1080p. Search any anime, download episodes, or follow your favourite anime for new episodes.</blockquote>
"""), reply_markup=keyboard)


@bot.on_message(filters.command("help"))
async def cmd_help(c, m):
    uid = m.from_user.id
    from bot.utils import HELP_ADMIN, HELP_USER, get_help_buttons
    text = HELP_ADMIN if (is_admin(uid) or is_owner(uid)) else HELP_USER
    await send_screen(c, m.chat.id, font(text), reply_markup=get_help_buttons(uid))
