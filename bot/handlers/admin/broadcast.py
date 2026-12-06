
import asyncio
import os
import time

from pyrogram import filters

from bot.bot_instance import bot
from bot.config import (
    DOWNLOAD_DIR, MAX_DOWNLOAD_WORKERS, MAX_QUEUE, MAX_UPLOAD_PARALLEL,
    THUMB_DIR, TOTAL_WORKERS, WORKER_DIR,
)
from bot.database import active_downloads, db, save_db, task_queue, worker_status
from bot.utils import fmt_bytes, fmt_time, is_admin
from bot.utils.buttons import danger_btn, kb, success_btn
from bot.utils.font import font


@bot.on_message(filters.command("gstatus"))
async def cmd_gst(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))
    w = sum(1 for s in worker_status.values() if s == "working")
    i = sum(1 for s in worker_status.values() if s == "idle")
    await m.reply(font(f"""
🌐 **Bot Status**

👥 People using the bot: {len(db['users'])}
📺 Anime being watched: {len(db['monitored'])}
📋 Waiting in line: {len(task_queue)} of {MAX_QUEUE}
📥 Running now: {len(active_downloads)}

⚙️ Helpers: {TOTAL_WORKERS}
🟢 Messages: 1 (always free)
🔵 Downloads: {MAX_DOWNLOAD_WORKERS}
├─ Busy: {w}
└─ Free: {i}
"""))

@bot.on_message(filters.command("cleanupspace"))
async def cmd_clean(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))
    cnt, freed = 0, 0
    for d in [DOWNLOAD_DIR, THUMB_DIR, WORKER_DIR]:
        if os.path.exists(d):
            for root, _, files in os.walk(d):
                for f in files:
                    try:
                        fp = os.path.join(root, f)
                        freed += os.path.getsize(fp)
                        os.unlink(fp)
                        cnt += 1
                    except: pass
    await m.reply(font(f"🧹 Removed {cnt} files and freed up {fmt_bytes(freed)}"))

@bot.on_message(filters.command("broadcast"))
async def cmd_broadcast(c, m):
    if not is_admin(m.from_user.id):
        return await m.reply(font("Only admins can use this."))


    if m.reply_to_message:
        broadcast_msg = m.reply_to_message

        btns = [
            [success_btn(font("✅ Send to everyone"), callback_data="broadcast_confirm")],
            [danger_btn(font("❌ Cancel"), callback_data="broadcast_cancel")]
        ]


        db['pending_broadcast'] = {
            'from_user': m.from_user.id,
            'chat_id': m.chat.id,
            'message_id': broadcast_msg.id,
            'type': 'forward'
        }
        save_db()

        total_users = len(db.get('users', {}))

        await m.reply(font(f"""
📢 **MESSAGE PREVIEW**
━━━━━━━━━━━━━━━━━━━━━━

📨 **Kind of message:** Forwarded
👥 **Going to:** {total_users} people

━━━━━━━━━━━━━━━━━━━━━━
⚠️ Do you want to send this to everyone?
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))
        return


    if len(m.text.split(None, 1)) > 1:
        text = m.text.split(None, 1)[1]

        btns = [
            [success_btn(font("✅ Send to everyone"), callback_data="broadcast_confirm")],
            [danger_btn(font("❌ Cancel"), callback_data="broadcast_cancel")]
        ]


        db['pending_broadcast'] = {
            'from_user': m.from_user.id,
            'chat_id': m.chat.id,
            'text': text,
            'type': 'text'
        }
        save_db()

        total_users = len(db.get('users', {}))

        await m.reply(font(f"""
📢 **MESSAGE PREVIEW**
━━━━━━━━━━━━━━━━━━━━━━

📨 **Kind of message:** Text
👥 **Going to:** {total_users} people

━━━━━━━━━━━━━━━━━━━━━━
📝 **What it says:**
━━━━━━━━━━━━━━━━━━━━━━

{text[:500]}{'...' if len(text) > 500 else ''}

━━━━━━━━━━━━━━━━━━━━━━
⚠️ Do you want to send this to everyone?
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))
        return


    await m.reply(font(f"""
📢 **SEND TO EVERYONE**
━━━━━━━━━━━━━━━━━━━━━━

📝 **Way 1:** Reply to a message
Reply to a message and send `/broadcast`

📝 **Way 2:** Type it with the command
`/broadcast Your message here`

━━━━━━━━━━━━━━━━━━━━━━
📌 **Try this:**
`/broadcast 🎉 New update released!`
━━━━━━━━━━━━━━━━━━━━━━
"""))


@bot.on_callback_query(filters.regex(r"^broadcast_"))
async def cb_broadcast(c, q):
    if not is_admin(q.from_user.id):
        return await q.answer(font("Only admins can use this."), show_alert=True)

    data = q.data

    if data == "broadcast_cancel":
        if 'pending_broadcast' in db:
            del db['pending_broadcast']
            save_db()
        return await q.message.edit(font("❌ **Stopped — nothing was sent**"))

    if data == "broadcast_confirm":
        if 'pending_broadcast' not in db:
            return await q.message.edit(font("❌ **Nothing is waiting to be sent**"))

        broadcast = db['pending_broadcast']

        await q.message.edit(font("📤 **Sending it now...**\n\n⏳ Please wait a bit..."))

        success = 0
        failed = 0
        blocked = 0

        all_users = list(db.get('users', {}).keys())
        total = len(all_users)

        start_time = time.time()

        for i, uid in enumerate(all_users):
            try:
                if broadcast['type'] == 'forward':
                    await c.forward_messages(
                        chat_id=uid,
                        from_chat_id=broadcast['chat_id'],
                        message_ids=broadcast['message_id']
                    )
                else:
                    await c.send_message(
                        uid,
                        font(f"""
📢 **A MESSAGE FOR YOU**
━━━━━━━━━━━━━━━━━━━━━━

{broadcast['text']}

━━━━━━━━━━━━━━━━━━━━━━
🤖 **Anime Auto Downloader**
"""
                        )
                    )
                success += 1

            except Exception as e:
                error_str = str(e).lower()
                if 'blocked' in error_str or 'deactivated' in error_str:
                    blocked += 1
                else:
                    failed += 1


            if (i + 1) % 10 == 0:
                try:
                    await q.message.edit(font(f"""
📤 **Sending...**
━━━━━━━━━━━━━━━━━━━━━━

📊 Sent so far: {i + 1} of {total}
✅ Reached: {success}
❌ Did not reach: {failed}
🚫 Blocked the bot: {blocked}

⏳ Please wait...
━━━━━━━━━━━━━━━━━━━━━━
"""))
                except:
                    pass

            await asyncio.sleep(0.1)

        elapsed = time.time() - start_time


        if 'pending_broadcast' in db:
            del db['pending_broadcast']
            save_db()

        await q.message.edit(font(f"""
✅ **ALL SENT!**
━━━━━━━━━━━━━━━━━━━━━━

📊 **WHAT HAPPENED:**
━━━━━━━━━━━━━━━━━━━━━━
👥 Total people: **{total}**
✅ Got it: **{success}**
❌ Did not get it: **{failed}**
🚫 Blocked the bot: **{blocked}**

⏱️ Took: **{fmt_time(elapsed)}**

━━━━━━━━━━━━━━━━━━━━━━
📢 Sent by: {q.from_user.first_name}
━━━━━━━━━━━━━━━━━━━━━━
"""))
