import time

from pyrogram import filters

from bot.bot_instance import bot
from bot.database import active_downloads, db, save_db
from bot.utils import fmt_time, is_admin
from bot.utils.font import font

# /cancel lists at most this many tasks in one message. Telegram caps a
# message at 4096 chars; one giant list (dozens of queued monitor tasks)
# raised MessageTooLong and the user got no reply at all (7 Dec 2026).
CANCEL_LIST_PAGE = 8


def _monitor_key_for_task(task):
    """Monitor entry (db['monitored'] key) a task belongs to, if any.

    Monitor tasks carry the monitor key as a prefix of content_key
    ('<key>_ep<ep>_<uid>', '<key>_ep<ep>_topup_<uid>', ...). Fall back
    to matching the task's series slug against the key's slug
    ('multi_<slug>' -> '<slug>'). Manual tasks match nothing.
    """
    ck = getattr(task, "content_key", "") or ""
    keys = sorted(db.get("monitored", {}).keys(), key=len, reverse=True)
    if ck:
        for k in keys:
            if ck.startswith(k + "_"):
                return k
    slug = getattr(task, "series_slug", "") or ""
    if slug:
        for k in keys:
            kslug = k[6:] if k.startswith("multi_") else k
            if kslug == slug:
                return k
    return None


def _pause_monitor(keys):
    """Pause monitoring for these monitor keys, so the monitor, the
    top-up check and the reconcile check all skip them. Returns the
    (key, title) pairs actually paused."""
    paused = []
    for k in keys:
        entry = db.get("monitored", {}).get(k)
        if entry is not None and not entry.get("paused"):
            entry["paused"] = True
            paused.append((k, entry.get("series_name") or k))
    if paused:
        save_db()
    return paused


@bot.on_message(filters.command("cancel"))
async def cmd_cancel(c, m):
    uid = m.from_user.id

    # /cancel all — stop every active task of the user (owner/admin:
    # every active task) and pause monitoring for those anime, so the
    # monitor does not queue the next batch right after.
    if len(m.command) >= 2 and m.command[1].strip().lower() == "all":
        targets = []
        for task in list(active_downloads.values()):
            if task.status in ["cancelled", "completed", "failed"]:
                continue
            if task.user_id == uid or is_admin(uid):
                targets.append(task)

        if not targets:
            return await m.reply(font("""
**No active tasks**

You have no downloads running now. Send an anime link to start one.
"""))

        keys = set()
        for task in targets:
            task.cancel()
            k = _monitor_key_for_task(task)
            if k:
                keys.add(k)
        paused = _pause_monitor(keys)

        names = ", ".join(t.series_name for t in targets[:3])
        if len(targets) > 3:
            names += f" and {len(targets) - 3} more"
        text = f"""
**Stopped {len(targets)} task(s).**

{names}

Files removed.
"""
        if paused:
            plist = "\n".join(f"• {title}" for _, title in paused)
            text += f"""
Monitoring is paused for:
{plist}

Use `/set_monitor <name>` to start it again.
"""
        await m.reply(font(text))
        print(f"❌ {len(targets)} task(s) cancelled by user {uid} (cancel all)")
        return

    if len(m.command) >= 2:
        cancel_id = m.command[1].strip()


        target_task = None
        for task_id, task in list(active_downloads.items()):
            if task.cancel_id == cancel_id:
                target_task = task
                break

        if not target_task:
            return await m.reply(font(f"""
**That task was not found.**

ID `{cancel_id}` is not there, or it is already done. Use `/cancel` to see your active tasks.
"""))


        if target_task.user_id != uid and not is_admin(uid):
            return await m.reply(font("**This is not your task.**\n\nYou can only stop your own tasks."))


        target_task.cancel()


        if target_task.status_obj:
            try:
                batch_info = ""
                if target_task.batch_mode:
                    batch_info = f"\nBatch: Episode {target_task.current_episode}/{target_task.total_episodes}"

                await target_task.status_obj.update(font(f"""
**Task stopped.**

**{target_task.series_name}**
Episode: {target_task.episode or 'N/A'}
Status: {target_task.status}{batch_info}

Downloaded files will be removed.
"""), force=True)
            except:
                pass

        await m.reply(font(f"""
**Task stopped.**

**{target_task.series_name}**
Episode: {target_task.episode or 'N/A'}
ID: `{cancel_id}`

Files removed.
"""))

        print(f"❌ Task cancelled by user {uid}: {target_task.task_id}")
        return


    user_tasks = []
    for task_id, task in active_downloads.items():
        if task.user_id == uid and task.status not in ["cancelled", "completed", "failed"]:
            user_tasks.append(task)

    if not user_tasks:
        return await m.reply(font(f"""
**No active tasks**

You have no downloads running now. Send an anime link to start one.
"""))

    text = """**Your active tasks**

"""
    for i, task in enumerate(user_tasks[:CANCEL_LIST_PAGE], 1):
        batch_info = ""
        if task.batch_mode:
            batch_info = f"\n   Batch: Ep {task.current_episode}/{task.total_episodes}"

        elapsed = time.time() - task.created_at
        text += f"""**{i}. {task.series_name}**
   Episode: {task.episode or 'N/A'} • {task.status}
   {fmt_time(elapsed)}{batch_info}
   Stop it: `/cancel {task.cancel_id}`

"""

    if len(user_tasks) > CANCEL_LIST_PAGE:
        text += f"""…and {len(user_tasks) - CANCEL_LIST_PAGE} more active tasks.
Use `/cancel <id>` for one, or `/cancel all` to stop them all.

"""
    text += f"""**Total active:** {len(user_tasks)}
"""
    await m.reply(font(text))
