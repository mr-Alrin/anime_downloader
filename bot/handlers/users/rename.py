
import time

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.utils import is_premium
from bot.utils.buttons import danger_btn, kb, primary_btn
from bot.utils.font import font





user_waiting_rename = {}

@bot.on_callback_query(filters.regex(r"^rename_"))
async def rename_callback(c, q):
    uid = q.from_user.id
    data = q.data

    if not is_premium(uid):
        return await q.answer(font("❌ Premium required!"), show_alert=True)

    if data == "rename_menu":
        rules = db.get('rename_rules', {}).get(uid, [])
        rules_text = ""
        if rules:
            for i, rule in enumerate(rules, 1):
                rules_text += f"{i}. `{rule}`\n"
        else:
            rules_text = "No rules set"

        btns = [[primary_btn(font("➕ Set Rename"), callback_data="rename_set")]]
        if rules:
            btns.append([danger_btn(font("🗑️ Remove Rename"), callback_data="rename_remove")])
            btns.append([danger_btn(font("🧹 Cleanup All"), callback_data="rename_cleanup")])
        btns.append([primary_btn(font("🔙 Back"), callback_data="help_user")])

        await q.message.edit(font(f"""
✏️ **RENAME SYSTEM**

━━━━━━━━━━━━━━━━━━━━━━
📝 **REMOVE UNWANTED TEXT**
━━━━━━━━━━━━━━━━━━━━━━

This feature removes unwanted text/tags
from your video filenames.

📌 **Examples:**
• Raretoonindia
• [RTI], [Toono]
• Hindinamedub, Toonworld4all

━━━━━━━━━━━━━━━━━━━━━━
📋 **YOUR RULES**
━━━━━━━━━━━━━━━━━━━━━━
{rules_text}

━━━━━━━━━━━━━━━━━━━━━━
💡 Separate multiple with comma (,)
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))

    elif data == "rename_set":
        user_waiting_rename[uid] = time.time()

        btns = [[danger_btn(font("❌ Cancel"), callback_data="rename_menu")]]

        await q.message.edit(font(f"""
✏️ **SET RENAME RULES**

━━━━━━━━━━━━━━━━━━━━━━
⏳ Send text to remove within **60 seconds**

📌 **Format Examples:**
• Single: `Raretoonindia`
• Multiple: `[RTI], Toono, Hindinamedub`
• Tags: `[Toonworld4all], [HindiDub]`

━━━━━━━━━━━━━━━━━━━━━━
⌛ **Waiting for your message...**
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))

    elif data == "rename_remove":
        rules = db.get('rename_rules', {}).get(uid, [])
        if not rules:
            return await q.answer(font("❌ No rules to remove!"), show_alert=True)

        btns = []
        for i, rule in enumerate(rules, 1):
            btns.append([danger_btn(font(f"❌ {i}. {rule}"), callback_data=f"rename_del_{i}")])
        btns.append([primary_btn(font("🔙 Back"), callback_data="rename_menu")])

        await q.message.edit(font(f"""
🗑️ **SELECT TO REMOVE**

━━━━━━━━━━━━━━━━━━━━━━
📝 **YOUR REMOVE LIST**
━━━━━━━━━━━━━━━━━━━━━━

Click to remove specific rule:
"""), reply_markup=kb(btns))

    elif data.startswith("rename_del_"):
        idx = int(data.split("_")[2]) - 1
        rules = db.get('rename_rules', {}).get(uid, [])

        if 0 <= idx < len(rules):
            removed = rules.pop(idx)
            if uid not in db['rename_rules']:
                db['rename_rules'][uid] = []
            db['rename_rules'][uid] = rules
            save_db()
            await q.answer(font(f"✅ Removed: {removed}"), show_alert=True)

        btns = [[primary_btn(font("🔙 Back"), callback_data="rename_menu")]]
        await q.message.edit(font("✅ **Rule Removed!**\n\nClick back to see updated list."), reply_markup=kb(btns))

    elif data == "rename_cleanup":
        btns = [
            [danger_btn(font("✅ Yes, Remove All"), callback_data="rename_cleanup_confirm")],
            [danger_btn(font("❌ Cancel"), callback_data="rename_menu")]
        ]

        rules_count = len(db.get('rename_rules', {}).get(uid, []))

        await q.message.edit(font(f"""
⚠️ **CONFIRM CLEANUP**

━━━━━━━━━━━━━━━━━━━━━━
Are you sure you want to remove
**ALL** rename rules?

📝 **Rules to delete:** {rules_count}
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))

    elif data == "rename_cleanup_confirm":
        if uid in db.get('rename_rules', {}):
            del db['rename_rules'][uid]
            save_db()

        btns = [[primary_btn(font("🔙 Back"), callback_data="rename_menu")]]
        await q.message.edit(font("✅ **All Rules Deleted!**"), reply_markup=kb(btns))

    await q.answer()
