



import os
import time
import asyncio
import traceback

from pyrogram import enums

from bot.database import Task
from bot.utils import fmt_bytes, fmt_time, get_quality
from bot.utils.anime_settings import anime_channel, normalize_slug, destination_display
from bot.utils.font import font
from bot.services.workers.tasks import process_task





async def process_batch(task, episodes, st):
    task.batch_mode = True
    task.total_episodes = len(episodes)

    results = {
        'success': [],
        'failed': [],
        'total_size': 0,
        'total_files': 0,
        'quality_stats': {'360P': 0, '480P': 0, '720P': 0, '1080P': 0}
    }

    all_ep_tasks = []
    batch_start_time = time.time()

    try:
        print(f"\n{'='*50}")
        print(f"🎬 BATCH START: {task.series_name}")
        print(f"📊 Total Episodes: {len(episodes)}")
        print(f"{'='*50}\n")

        for idx, ep_item in enumerate(episodes, 1):
            task.current_episode = idx
            ep_task = None

            if task.cancelled:
                print(f"❌ Batch cancelled at episode {idx}/{len(episodes)}")
                await st.update(font(f"""
❌ **Batch Stopped!**

📺 **{task.series_name}**
✅ Done: {len(results['success'])} episodes
❌ Stopped at: Episode {idx}/{len(episodes)}

🗑️ The rest were skipped.
"""), force=True)
                break

            if isinstance(ep_item, tuple):
                if len(ep_item) == 2:
                    ep_num, ep_url_or_data = ep_item
                    ep_season = None
                elif len(ep_item) >= 3:
                    ep_season = ep_item[0]
                    ep_num = ep_item[1]
                    ep_url_or_data = ep_item[2]
                else:
                    ep_num = ep_item[1] if len(ep_item) > 1 else idx
                    ep_url_or_data = ep_item[2] if len(ep_item) > 2 else ep_item[-1]
                    ep_season = None
            elif isinstance(ep_item, dict):
                ep_num = ep_item.get('episode', idx)
                ep_url_or_data = ep_item.get('url') or ep_item.get('qualities', {})
                ep_season = ep_item.get('season')
            else:
                ep_num = idx
                ep_url_or_data = str(ep_item)
                ep_season = None

            print(f"\n[Batch {idx}/{len(episodes)}] Starting Episode {ep_num}")

            await st.update(font(f"""
📥 **Batch In Progress**

📺 **{task.series_name}**
🎬 Episode {ep_num} • {idx} of {len(episodes)}
✅ Done: {len(results['success'])} • ❌ Failed: {len(results['failed'])} • ⏳ Left: {len(episodes) - idx + 1}
"""), force=True)

            try:
                if isinstance(ep_url_or_data, str):
                    ep_url = ep_url_or_data
                elif isinstance(ep_url_or_data, dict):
                    ep_url = task.url
                else:
                    ep_url = str(ep_url_or_data)

                ep_task = Task(
                    task.user_id,
                    task.chat_id,
                    "episode",
                    f"{task.content_key}_ep{ep_num}",
                    ep_url
                )
                ep_task.series_name = task.series_name
                ep_task.series_slug = getattr(task, 'series_slug', None)
                ep_task.episode = ep_num
                if ep_season:
                    ep_task.season = ep_season
                ep_task.batch_mode = True
                ep_task.current_episode = idx
                ep_task.total_episodes = len(episodes)
                ep_task.is_batch_child = True
                ep_task.site_key = getattr(task, 'site_key', None)
                ep_task.anime_flow = getattr(task, 'anime_flow', False)
                ep_task.channel_only = getattr(task, 'channel_only', False)
                ep_task.anime_channel_id = getattr(task, 'anime_channel_id', None)
                ep_task.channel_name = getattr(task, 'channel_name', None)
                ep_task.delivery_mode = getattr(task, 'delivery_mode', None)

                if isinstance(ep_url_or_data, dict) and 'qualities' in ep_url_or_data:
                    ep_task.episode_data = ep_url_or_data

                all_ep_tasks.append(ep_task)

                for sub in task.subscribers:
                    ep_task.add_subscriber(sub['user_id'], sub['chat_id'])

                result = await process_task(ep_task, st)

                # A batch needs its episodes in the anime's channel
                # when the anime has a channel set (/set_channel).
                needs_channel = bool(getattr(task, 'channel_only', False)) or bool(
                    anime_channel(normalize_slug(task.series_name), user_id=task.user_id)
                )
                if result and hasattr(ep_task, 'valid_files') and ep_task.valid_files:
                    if needs_channel and not getattr(ep_task, 'channel_uploaded', False):
                        results['failed'].append((ep_num, "Could not send to channel"))
                        print(f"❌ Episode {ep_num} - FAILED (channel upload)")
                    else:
                        valid_files = ep_task.valid_files
                        file_sizes = getattr(ep_task, 'file_sizes', {})
                        episode_size = sum(file_sizes.values())

                        results['success'].append((ep_num, valid_files, episode_size))
                        results['total_files'] += len(valid_files)
                        results['total_size'] += episode_size

                        for f in valid_files:
                            fname = os.path.basename(f).lower()
                            if '1080' in fname: results['quality_stats']['1080P'] += 1
                            elif '720' in fname: results['quality_stats']['720P'] += 1
                            elif '480' in fname: results['quality_stats']['480P'] += 1
                            elif '360' in fname: results['quality_stats']['360P'] += 1

                        print(f"✅ Episode {ep_num} - SUCCESS ({len(valid_files)} files, {fmt_bytes(episode_size)})")
                else:
                    results['failed'].append((ep_num, "Could not download"))
                    print(f"❌ Episode {ep_num} - FAILED")

            except Exception as e:
                results['failed'].append((ep_num, str(e)[:30]))
                print(f"❌ Episode {ep_num} - ERROR: {e}")
                traceback.print_exc()

            if ep_task:
                try:
                    ep_task.cleanup()
                except:
                    pass

            if idx < len(episodes):
                await st.update(font(f"✅ **Episode {ep_num} is done!**\n\n⏳ Next one starts in 5 seconds..."), force=True)
                await asyncio.sleep(5)

        total_time = time.time() - batch_start_time

        quality_lines = ""
        for q, count in results['quality_stats'].items():
            if count > 0:
                quality_lines += f"   🔸 {q}: {count} files\n"

        all_file_sizes = {}
        for ep_t in all_ep_tasks:
            if hasattr(ep_t, 'file_sizes'):
                all_file_sizes.update(ep_t.file_sizes)

        success_lines = ""
        for ep_num, files, size in results['success']:
            success_lines += f"\n📺 **Episode {ep_num}** ({fmt_bytes(size)})\n"
            for f in files:
                fname = os.path.basename(f)
                q = get_quality(fname)
                fsize = all_file_sizes.get(f, 0)
                success_lines += f"   ✓ {q} ({fmt_bytes(fsize)})\n"

        failed_lines = ""
        if results['failed']:
            failed_lines = "\n⚠️ **EPISODES THAT DIDN'T WORK**\n"
            for ep_num, error in results['failed']:
                failed_lines += f"   ❌ Episode {ep_num} - {error}\n"

        first_ep = episodes[0][0] if isinstance(episodes[0], (tuple, list)) else 1
        last_ep = episodes[-1][0] if isinstance(episodes[-1], (tuple, list)) else len(episodes)

        summary = f"""
🎉 **All Done — Batch Finished!**

📺 **{task.series_name}**
📔 Episodes: {first_ep} to {last_ep} • In total: {len(episodes)}

✅ Done: {len(results['success'])} • ❌ Failed: {len(results['failed'])}

📁 Files: {results['total_files']} • 💾 Total size: {fmt_bytes(results['total_size'])}

**Quality Split:**
{quality_lines}

✅ **SENT EPISODES**
{success_lines}
{failed_lines}
👥 Sent to: {destination_display(task)} • ⏱️ {fmt_time(total_time)}
"""
        if len(results['success']) == len(episodes):
            summary += "\n🎊 **Every episode reached its place!**"

        await st.update(font(summary), force=True, parse_mode=enums.ParseMode.HTML)

        return True

    except Exception as e:
        print(f"Batch Error: {e}")
        traceback.print_exc()
        await st.send(font(f"❌ Something went wrong with the batch: {str(e)[:100]}"))
        return False
    finally:
        for ep_t in all_ep_tasks:
            try:
                ep_t.cleanup()
            except:
                pass
