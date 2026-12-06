



import asyncio
import traceback

from bot.bot_instance import bot
from bot.database import (
    task_queue, active_downloads, worker_status,
    download_semaphore, batch_semaphore, queue_lock
)
from bot.utils.font import font
from bot.services.workers.tasks import process_task
from bot.services.workers.batch import process_batch



_sf = False
_rf = False





async def delayed_cleanup(task, delay):
    try:
        await asyncio.sleep(delay)
        task.cleanup()
    except:
        pass





async def download_worker(wid):
    global download_semaphore, batch_semaphore, queue_lock

    worker_status[wid] = "idle"
    print(f"[Download Worker {wid}] Started")

    while True:
        try:
            if _sf or _rf:
                break

            t = None
            async with queue_lock:
                if task_queue:
                    t = task_queue.popleft()

            if t is None:
                await asyncio.sleep(1)
                continue

            task = t['task']
            task_id = task.task_id

            if task.cancelled:
                print(f"[Worker {wid}] Task {task_id} was cancelled in queue, skipping")
                if task_id in active_downloads:
                    del active_downloads[task_id]
                task.cleanup()
                continue

            semaphore = batch_semaphore if t['type'] == 'batch' else download_semaphore

            async with semaphore:
                worker_status[wid] = "working"
                active_downloads[task_id] = task
                print(f"[Worker {wid}] Processing: {task_id}")

                try:
                    if t['type'] == 'single':
                        await process_task(task, t['status'])
                    elif t['type'] == 'batch':
                        await process_batch(task, t['episodes'], t['status'])
                except Exception as e:
                    print(f"[Worker {wid}] Error: {e}")
                    traceback.print_exc()
                    try:
                        for sub in task.subscribers:
                            await bot.send_message(sub['chat_id'], font(f"❌ Something went wrong: {str(e)[:100]}"))
                    except:
                        pass
                finally:
                    worker_status[wid] = "idle"
                    if task_id in active_downloads:
                        del active_downloads[task_id]

        except Exception as e:
            print(f"[Worker {wid}] Loop error: {e}")
            traceback.print_exc()
            await asyncio.sleep(5)
