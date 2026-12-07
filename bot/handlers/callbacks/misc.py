from pyrogram import filters

from bot.bot_instance import bot
from bot.config import COOLDOWN_TIME
from bot.database import db
from bot.utils import (
    HELP_ADMIN, HELP_OWNER, HELP_USER, get_help_buttons, get_start_buttons,
    ABOUT_TEXT, CHANNELS_TEXT,
    get_premium_days_left, is_admin, is_owner, is_premium, role,
)
from bot.utils.buttons import kb, primary_btn, danger_btn, default_btn
from bot.utils.font import font
from pyrogram import enums


def is_master(uid):
    return uid in db.get('masters', set())


@bot.on_callback_query(filters.regex(r"^(help_user|help_admin|help_owner|help_master|back_main|show_about|show_channels|start_main)$"))
async def button_handler(c, q):
    uid = q.from_user.id
    data = q.data

    back_btn = kb([
        [primary_btn(font("🔙 Back to Menu"), callback_data="back_main")]
    ])

    # Back + Close in a single row (6 Dec 2026, user asked).
    about_back_btn = kb([[
        default_btn(font("Back"), callback_data="start_main"),
        danger_btn(font("Close"), callback_data="anime_close"),
    ]])

    user_extra_btns = kb([
        [
            primary_btn(font("✏️ Rename"), callback_data="rename_menu"),
            primary_btn(font("🏷️ Metadata"), callback_data="meta_menu")
        ],
        [primary_btn(font("🔙 Back to Menu"), callback_data="back_main")]
    ])

    try:
        if data == "show_about":
            await q.message.edit(
                font(ABOUT_TEXT), reply_markup=about_back_btn,
                parse_mode=enums.ParseMode.HTML,
            )

        elif data == "show_channels":
            await q.message.edit(
                font(CHANNELS_TEXT), reply_markup=about_back_btn,
                parse_mode=enums.ParseMode.HTML,
            )

        elif data == "start_main":
            name = q.from_user.first_name
            await q.message.edit(font(f"""
<b>Hi {name}! 👋</b>

<blockquote>I find anime in Hindi and send it to you — in 360p, 720p and 1080p. Search any anime, download episodes, or follow your favourite anime for new episodes.</blockquote>
"""), reply_markup=get_start_buttons(), parse_mode=enums.ParseMode.HTML)

        elif data == "help_user":
            # HELP_USER is ~1185 UTF-16 units — over Telegram's
            # 1024-char media-caption limit, so editing the /help
            # photo's caption with it fails with 400
            # MEDIA_CAPTION_TOO_LONG (seen live 7 Dec 2026: tapping
            # "User Commands" popped "Something went wrong!"). Keep
            # the photo, point at the full list sent as a text
            # message (4096-char limit) below it.
            try:
                await q.message.edit_caption(
                    font("📺 <b>User Commands</b> — full list below 👇"),
                    reply_markup=back_btn,
                    parse_mode=enums.ParseMode.HTML,
                )
            except Exception:
                pass
            await q.message.reply_text(
                font(HELP_USER), reply_markup=user_extra_btns
            )

        elif data == "help_admin":
            if is_admin(uid) or is_owner(uid) or is_master(uid):
                await q.message.edit(font(HELP_ADMIN), reply_markup=back_btn)
            else:
                await q.answer(font("❌ You need admin access for this!"), show_alert=True)

        elif data == "help_owner":
            if is_owner(uid) or is_master(uid):
                await q.message.edit(font(HELP_OWNER), reply_markup=back_btn)
            else:
                await q.answer(font("❌ Only the owner can do this!"), show_alert=True)

        elif data == "back_main":
            keyboard = get_start_buttons()

            if is_owner(uid):
                premium_status = "👑 Owner (Lifetime)"
            elif is_admin(uid):
                premium_status = "⚔️ Admin (Lifetime)"
            elif is_master(uid):
                premium_status = "🔱 Master (Full Access)"
            elif is_premium(uid):
                days_left = get_premium_days_left(uid)
                premium_status = f"💎 Premium ({days_left} days left)"
            else:
                premium_status = "🆓 Free User"

            name = q.from_user.first_name

            await q.message.edit(font(f"""
🎌 **Anime Auto Downloader**

Hi **{name}**! 👋
{role(uid)}
💎 {premium_status}
⏳ Wait {COOLDOWN_TIME}s between requests

/set - Follow an anime
/batch - Download many episodes at once
/list - See what you follow
/help - See all commands

👑 Developed by <a href="https://t.me/dr_nginx">Lula Coder</a>
"""), reply_markup=keyboard, parse_mode=enums.ParseMode.HTML)

        await q.answer()

    except Exception as e:
        print(f"Callback error: {e}")
        await q.answer(font("❌ Something went wrong!"), show_alert=True)
