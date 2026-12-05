from pyrogram import filters

from bot.bot_instance import bot
from bot.config import COOLDOWN_TIME
from bot.database import db
from bot.utils import (
    HELP_ADMIN, HELP_OWNER, HELP_USER, get_help_buttons,
    get_premium_days_left, is_admin, is_owner, is_premium, role,
)
from bot.utils.buttons import kb, primary_btn
from bot.utils.font import font


def is_master(uid):
    return uid in db.get('masters', set())


@bot.on_callback_query(filters.regex(r"^(help_user|help_admin|help_owner|help_master|back_main)$"))
async def button_handler(c, q):
    uid = q.from_user.id
    data = q.data

    back_btn = kb([
        [primary_btn(font("🔙 Back to Menu"), callback_data="back_main")]
    ])

    user_extra_btns = kb([
        [
            primary_btn(font("✏️ Rename"), callback_data="rename_menu"),
            primary_btn(font("🏷️ Metadata"), callback_data="meta_menu")
        ],
        [primary_btn(font("🔙 Back to Menu"), callback_data="back_main")]
    ])

    try:
        if data == "help_user":
            await q.message.edit(font(HELP_USER), reply_markup=user_extra_btns)

        elif data == "help_admin":
            if is_admin(uid) or is_owner(uid) or is_master(uid):
                await q.message.edit(font(HELP_ADMIN), reply_markup=back_btn)
            else:
                await q.answer(font("❌ Admin access required!"), show_alert=True)

        elif data == "help_owner":
            if is_owner(uid) or is_master(uid):
                await q.message.edit(font(HELP_OWNER), reply_markup=back_btn)
            else:
                await q.answer(font("❌ Owner access required!"), show_alert=True)

        elif data == "back_main":
            keyboard = get_help_buttons(uid)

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
⏳ Cooldown: {COOLDOWN_TIME}s

/set - Monitor anime
/batch - Batch download
/list - Your list
/help - All commands

👑 Developed by **Lula Coder**
"""), reply_markup=keyboard)

        await q.answer()

    except Exception as e:
        print(f"Callback error: {e}")
        await q.answer(font("❌ Error occurred!"), show_alert=True)
