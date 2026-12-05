
import time

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import active_downloads
from bot.utils import fmt_time, is_admin
from bot.utils.font import font


@bot.on_message(filters.command("cancel"))
async def cmd_cancel(c, m):
    uid = m.from_user.id


    if len(m.command) >= 2:
        cancel_id = m.command[1].strip()


        target_task = None
        for task_id, task in list(active_downloads.items()):
            if task.cancel_id == cancel_id:
                target_task = task
                break

        if not target_task:
            return await m.reply(font(f"""
❌ **Task Not Found!**

ID `{cancel_id}` not found or already done. Use `/cancel` to see active tasks.
"""))


        if target_task.user_id != uid and not is_admin(uid):
            return await m.reply(font("❌ **Not your task!**\n\nYou can only cancel your own tasks."))


        target_task.cancel()


        if target_task.status_obj:
            try:
                batch_info = ""
                if target_task.batch_mode:
                    batch_info = f"\n📑 Batch: Episode {target_task.current_episode}/{target_task.total_episodes}"

                await target_task.status_obj.update(font(f"""
❌ **TASK CANCELLED!**

🎬 **{target_task.series_name}**
📺 Episode: {target_task.episode or 'N/A'}
📊 Status: {target_task.status}{batch_info}

🗑️ Downloaded files will be cleaned up.
"""), force=True)
            except:
                pass

        await m.reply(font(f"""
✅ **Task Cancelled!**

🎬 **{target_task.series_name}**
📺 Episode: {target_task.episode or 'N/A'}
🆔 ID: `{cancel_id}`

🗑️ Files cleaned up.
"""))

        print(f"❌ Task cancelled by user {uid}: {target_task.task_id}")
        return


    user_tasks = []
    for task_id, task in active_downloads.items():
        if task.user_id == uid and task.status not in ["cancelled", "completed", "failed"]:
            user_tasks.append(task)

    if not user_tasks:
        return await m.reply(font(f"""
ℹ️ **No Active Tasks**

You have no active downloads. Send an anime URL to start!
"""))

    text = """📋 **YOUR ACTIVE TASKS**

"""
    for i, task in enumerate(user_tasks, 1):
        batch_info = ""
        if task.batch_mode:
            batch_info = f"\n   📑 Batch: Ep {task.current_episode}/{task.total_episodes}"

        elapsed = time.time() - task.created_at
        text += f"""**{i}. {task.series_name}**
   📺 Episode: {task.episode or 'N/A'} • 📊 {task.status}
   ⏱️ {fmt_time(elapsed)}{batch_info}
   ❌ Cancel: `/cancel {task.cancel_id}`

"""

    text += f"""📊 **Total Active:** {len(user_tasks)}
"""
    await m.reply(font(text))
