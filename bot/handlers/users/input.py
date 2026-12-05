
import time

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.handlers.users.rename import user_waiting_rename
from bot.handlers.users.urls import handle_url
from bot.utils import is_premium
from bot.utils.buttons import danger_btn, kb, primary_btn
from bot.utils.font import font






@bot.on_message(filters.text & filters.private & ~filters.command([
    'start', 'set', 'batch', 'list', 'del', 'time', 'status', 'gstatus',
    'cleanup', 'thum', 'seethum', 'delthum', 'setcaption', 'seecaption',
    'delcaption', 'ban', 'unban', 'seeban', 'admin', 'radmin', 'seeadmin',
    'reset', 'dashboard', 'pm', 'repm', 'pmlist', 'npcleanup',
    'backup', 'update', 'restore', 'free', 'unfree', 'validate', 'domain', 'broadcast',
    'cleanupspace', 'website',
    'cancel', 'l0',
    'anime', 'set_channel', 'set_thumb', 'set_monitor', 'set_rename'
]))
async def handle_text_input(c, m):
    uid = m.from_user.id
    text = m.text.strip()


    if text.startswith("http://") or text.startswith("https://"):
        await handle_url(c, m)
        return


    if uid in user_waiting_rename:
        wait_time = user_waiting_rename[uid]
        if time.time() - wait_time > 60:
            del user_waiting_rename[uid]
            return await m.reply(font("❌ **Timeout!** Please try again."))

        del user_waiting_rename[uid]


        new_rules = [r.strip() for r in text.split(',') if r.strip()]

        if not new_rules:
            return await m.reply(font("❌ **Invalid input!** Please provide text to remove."))


        if uid not in db.get('rename_rules', {}):
            if 'rename_rules' not in db:
                db['rename_rules'] = {}
            db['rename_rules'][uid] = []

        db['rename_rules'][uid].extend(new_rules)
        save_db()

        rules_text = "\n".join([f"{i}. `{r}`" for i, r in enumerate(db['rename_rules'][uid], 1)])

        btns = kb([
            [primary_btn(font("➕ Set Rename"), callback_data="rename_set")],
            [danger_btn(font("🗑️ Remove Rename"), callback_data="rename_remove")],
            [danger_btn(font("🧹 Cleanup All"), callback_data="rename_cleanup")],
            [primary_btn(font("🔙 Back"), callback_data="help_user")]
        ])

        await m.reply(font(f"""
✅ **Rename Rules Added!**

━━━━━━━━━━━━━━━━━━━━━━
📝 **YOUR REMOVE LIST**
━━━━━━━━━━━━━━━━━━━━━━
{rules_text}

━━━━━━━━━━━━━━━━━━━━━━
📌 **Example:**
Before: `[RTI]_Naruto_Toono_Ep01.mp4`
After:  `Naruto_Ep01.mp4`
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=btns)
        return


    if uid in user_waiting_meta:
        field = user_waiting_meta[uid].get('field')
        wait_time = user_waiting_meta[uid].get('time', 0)

        if time.time() - wait_time > 60:
            del user_waiting_meta[uid]
            return await m.reply(font("❌ **Timeout!** Please try again."))

        del user_waiting_meta[uid]


        if uid not in db.get('metadata', {}):
            if 'metadata' not in db:
                db['metadata'] = {}
            db['metadata'][uid] = {}

        db['metadata'][uid]['tag'] = text
        save_db()

        btns = kb([
            [primary_btn(font("👀 Preview"), callback_data="meta_preview")],
            [primary_btn(font("🔙 Back to Metadata"), callback_data="meta_menu")]
        ])

        await m.reply(font(f"""
✅ **Tag Set Successfully!**

━━━━━━━━━━━━━━━━━━━━━━
🏷️ Tag: `{text}`
━━━━━━━━━━━━━━━━━━━━━━

📋 **Will be applied to:**
• Title: [{text}] Filename
• Author: {text}
• Artist: {text}
• Comment: {text}
• Album: {text}
• Show: {text}
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=btns)
        return




user_waiting_meta = {}

@bot.on_callback_query(filters.regex(r"^meta_"))
async def metadata_callback(c, q):
    uid = q.from_user.id
    data = q.data

    if not is_premium(uid):
        return await q.answer(font("❌ Premium required!"), show_alert=True)

    user_meta = db.get('metadata', {}).get(uid, {})
    current_tag = user_meta.get('tag', 'Not Set')

    if data == "meta_menu":
        btns = [
            [primary_btn(font("🏷️ Set Tag"), callback_data="meta_set_tag")],
            [primary_btn(font("👀 Preview"), callback_data="meta_preview")],
            [danger_btn(font("🗑️ Reset"), callback_data="meta_reset")],
            [primary_btn(font("🔙 Back"), callback_data="help_user")]
        ]

        await q.message.edit(font(f"""
🏷️ **METADATA EDITOR**

━━━━━━━━━━━━━━━━━━━━━━
📝 **CURRENT TAG**
━━━━━━━━━━━━━━━━━━━━━━
🏷️ Tag: `{current_tag}`

━━━━━━━━━━━━━━━━━━━━━━
ℹ️ **HOW IT WORKS**
━━━━━━━━━━━━━━━━━━━━━━

Set your tag (e.g., `@YourChannel`)

It will be applied to:
• 📌 Title: [Tag] Filename
• 👤 Author: Tag
• 🎬 Artist: Tag
• 📝 Comment: Tag
• 💿 Album: Tag
• 📺 Show: Tag

━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))

    elif data == "meta_set_tag":
        user_waiting_meta[uid] = {'field': 'tag', 'time': time.time()}

        btns = [[danger_btn(font("❌ Cancel"), callback_data="meta_menu")]]

        await q.message.edit(font(f"""
🏷️ **SET YOUR TAG**

━━━━━━━━━━━━━━━━━━━━━━
⏳ Send your tag within **60 seconds**

📌 **Examples:**
• `YourChannel`
• `YourName`

━━━━━━━━━━━━━━━━━━━━━━
⌛ **Waiting for your message...**
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))

    elif data == "meta_preview":
        if current_tag == 'Not Set':
            return await q.answer(font("❌ Set a tag first!"), show_alert=True)

        btns = [[primary_btn(font("🔙 Back"), callback_data="meta_menu")]]

        await q.message.edit(font(f"""
👀 **METADATA PREVIEW**

━━━━━━━━━━━━━━━━━━━━━━
📁 **Sample Filename:**
`[{current_tag}] Naruto S01E05 720p.mkv`

━━━━━━━━━━━━━━━━━━━━━━
📋 **Metadata Applied:**
━━━━━━━━━━━━━━━━━━━━━━
📌 Title: `[{current_tag}] Naruto S01E05 720p`
👤 Author: `{current_tag}`
🎬 Artist: `{current_tag}`
📝 Comment: `{current_tag}`
💿 Album: `{current_tag}`
📺 Show: `{current_tag}`
━━━━━━━━━━━━━━━━━━━━━━

ℹ️ Real Quality & Languages preserved!
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))

    elif data == "meta_reset":
        btns = [
            [danger_btn(font("✅ Yes, Reset"), callback_data="meta_reset_confirm")],
            [danger_btn(font("❌ Cancel"), callback_data="meta_menu")]
        ]

        await q.message.edit(font(f"""
⚠️ **CONFIRM RESET**

━━━━━━━━━━━━━━━━━━━━━━
Remove your metadata tag?

Current Tag: `{current_tag}`
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))

    elif data == "meta_reset_confirm":
        if uid in db.get('metadata', {}):
            del db['metadata'][uid]
            save_db()

        btns = [[primary_btn(font("🔙 Back"), callback_data="meta_menu")]]
        await q.message.edit(font("✅ **Metadata Reset!**\n\nTag removed."), reply_markup=kb(btns))

    await q.answer()

@bot.on_message(filters.text & filters.private & ~filters.command([
    'start', 'set', 'batch', 'list', 'del', 'time', 'status', 'gstatus',
    'cleanup', 'thum', 'seethum', 'delthum', 'setcaption', 'seecaption',
    'delcaption', 'ban', 'unban', 'seeban', 'admin', 'radmin', 'seeadmin',
    'reset', 'dashboard', 'pm', 'repm', 'pmlist', 'npcleanup',
    'backup', 'update', 'restore', 'validate', 'domain', 'broadcast',
    'cleanupspace', 'website',
    'cancel',
    'anime', 'set_channel', 'set_thumb', 'set_monitor', 'set_rename'
]))
async def auto_url_handler(c, m):
    text = m.text.strip()
    if text.startswith("http://") or text.startswith("https://"):
        await handle_url(c, m)
