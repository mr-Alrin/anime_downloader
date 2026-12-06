
import asyncio
import os
import re
import time
import traceback
import requests
import urllib.parse
from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.config import FILE_CLEANUP_TIME, MAX_FILE_SIZE, PROGRESS_UPDATE_INTERVAL
from bot.database import Task
from bot.services.scrapers import Downloader, GDFlixDownloader, SmartCodedewResolver
from bot.utils.status import Status
from bot.services.workers import Uploader, delayed_cleanup
from bot.utils import (
    cooldown_check, detect_website, ensure_mp4_extension, fmt_bytes,
    fmt_time, is_admin, is_banned, is_owner, is_zip_file, premium_check,
    progress_bar, split_video, update_cooldown,
)
from bot.utils.font import font





@bot.on_message(filters.command("l0"))
async def cmd_leech(c, m):
    uid = m.from_user.id
    cid = m.chat.id

    if is_banned(uid):
        return await m.reply(font("🚫 You can't use this bot"))

    # Leech is NOT an anime command (6 Dec 2026, user asked): premium
    # users may only use anime commands, so /l0 is owner/admin only.
    if not is_owner(uid) and not is_admin(uid):
        return await m.reply(font("Only the owner and admins can use this."))

    if not await premium_check(m):
        return

    if not await cooldown_check(m):
        return


    args = m.text.split(None)

    if len(args) < 2:
        return await m.reply(font(f"""
📥 **Grab a File**

`/l0 <link>` — Download it and send it here
`/l0 <link> -e` — Download, unzip, then send it
`/l0 <link> -e <password>` — Unzip with a password

🌐 Works with GDFlix, Toono, RareAnimes, AnimeDubHindi, Swift, Codedew, or any direct link.
<blockquote>Files bigger than 1.9 GB are split for you. ZIP files can be unzipped.</blockquote>
"""), parse_mode=enums.ParseMode.HTML)

    url = args[1]
    extract_mode = False
    zip_password = None


    if len(args) >= 3 and args[2].lower() == '-e':
        extract_mode = True
        if len(args) >= 4:
            zip_password = args[3]


    if not url.startswith('http://') and not url.startswith('https://'):
        return await m.reply(font("❌ **That link does not work!**\n\nLinks must start with http:// or https://"))

    update_cooldown(uid)

    st = Status(c, cid)




    site_key, site_data = detect_website(url)

    if site_key:
        site_name = site_data['name']
        await st.create(font(f"""
📥 **Getting your file...**

{site_name} **found!**
🔗 `{url[:50]}{'...' if len(url) > 50 else ''}`
📦 Unzip: {'✅ Yes' if extract_mode else '❌ No'}
"""))
    else:
        await st.create(font(f"""
📥 **Getting your file...**

🔗 **Direct link**
🔗 `{url[:50]}{'...' if len(url) > 50 else ''}`
📦 Unzip: {'✅ Yes' if extract_mode else '❌ No'} • 🔐 Password: {'✅ Set' if zip_password else '❌ None'}
"""))

    try:

        content_key = f"leech_{uid}_{int(time.time())}"
        task = Task(uid, cid, "leech", content_key, url)
        task.series_name = "Leech Download"
        task.is_movie = True

        download_dir = task.directory
        downloaded_files = []






        if site_key == 'gdflix' or ('gdflix' in url.lower() and '/file/' in url):
            print(f"📦 Using GDFlix method for leech")
            await st.update(font("📦 **Getting it from GDFlix...**"), force=True)

            dl = GDFlixDownloader(task, st)
            result = await dl.download_from_gdflix(url)

            if result and os.path.exists(result):
                downloaded_files.append(result)


        elif site_key == 'swift' or 'multiquality' in url.lower():
            print(f"⚡ Using Swift method for leech")
            await st.update(font("⚡ **Getting it from Swift...**"), force=True)

            dl = Downloader(task, st)
            files = await dl.download(url)
            if files:
                downloaded_files.extend(files)


        elif site_key == 'codedew' or 'codedew.com' in url.lower():
            print(f"🔗 Using Codedew method for leech")
            await st.update(font("🔗 **Opening your Codedew link...**"), force=True)


            resolver = SmartCodedewResolver(st)
            swift_url = await resolver.resolve(url)

            if swift_url:
                dl = Downloader(task, st)
                files = await dl.download(swift_url)
                if files:
                    downloaded_files.extend(files)


        else:
            print(f"📥 Using direct download for leech")
            await st.update(font("📥 **Downloading now...**"), force=True)


            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            }

            response = requests.get(url, headers=headers, stream=True, timeout=300)
            response.raise_for_status()


            filename = None
            if "content-disposition" in response.headers:
                cd = response.headers["content-disposition"]
                fname_match = re.findall(r"filename\*?=([^;]+)", cd, re.IGNORECASE)
                if fname_match:
                    filename = fname_match[0].strip().strip('"').strip("'")
                    if "UTF-8''" in filename:
                        filename = filename.split("UTF-8''")[-1]
                    filename = urllib.parse.unquote(filename)

            if not filename:
                filename = urllib.parse.unquote(url.split("/")[-1].split("?")[0])

            if not filename or len(filename) < 3:

                content_type = response.headers.get('content-type', '')
                if 'video' in content_type:
                    filename = f"leech_{int(time.time())}.mp4"
                elif 'zip' in content_type:
                    filename = f"leech_{int(time.time())}.zip"
                else:
                    filename = f"leech_{int(time.time())}"

            save_path = os.path.join(download_dir, filename)
            total_size = int(response.headers.get('content-length', 0))


            downloaded = 0
            start_time = time.time()
            last_update = start_time

            with open(save_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if task.cancelled:
                        f.close()
                        try:
                            os.remove(save_path)
                        except:
                            pass
                        return await st.update(font("❌ **Stopped!**"), force=True)

                    f.write(chunk)
                    downloaded += len(chunk)

                    now = time.time()
                    if now - last_update >= PROGRESS_UPDATE_INTERVAL:
                        elapsed = now - start_time
                        speed = downloaded / elapsed if elapsed > 0 else 0

                        if total_size > 0:
                            pct = (downloaded / total_size) * 100
                            eta = (total_size - downloaded) / speed if speed > 0 else 0
                        else:
                            pct = 0
                            eta = 0

                        bar = progress_bar(pct)

                        await st.update(font(f"""
📥 **Downloading your file...**

📁 `{filename[:40]}{'...' if len(filename) > 40 else ''}`
{bar} **{pct:.1f}%**
📦 {fmt_bytes(downloaded)} / {fmt_bytes(total_size) if total_size > 0 else '???'}
⚡ {fmt_bytes(speed)}/s | ⏱️ {fmt_time(eta)}

❌ Stop it: `/cancel {task.cancel_id}`
"""), force=True)
                        last_update = now

            if os.path.exists(save_path) and os.path.getsize(save_path) > 1024:
                downloaded_files.append(save_path)
                print(f"✅ Direct download: {filename} ({fmt_bytes(os.path.getsize(save_path))})")




        if not downloaded_files:
            await st.update(font("❌ **Download did not work!**\n\nNothing came through."), force=True)
            task.cleanup()
            return




        files_to_upload = []

        if extract_mode:
            for filepath in downloaded_files:

                if is_zip_file(filepath):
                    await st.update(font(f"""
📦 **Opening your ZIP...**

📁 `{os.path.basename(filepath)}`
🔐 Password: {'Yes' if zip_password else 'No'}
"""), force=True)

                    import zipfile

                    try:
                        extract_dir = os.path.join(download_dir, f"extracted_{int(time.time())}")
                        os.makedirs(extract_dir, exist_ok=True)

                        with zipfile.ZipFile(filepath, 'r') as zip_ref:
                            if zip_password:
                                zip_ref.extractall(extract_dir, pwd=zip_password.encode())
                            else:
                                zip_ref.extractall(extract_dir)


                        for root, dirs, files_in_dir in os.walk(extract_dir):
                            for file in files_in_dir:
                                file_path = os.path.join(root, file)
                                if os.path.getsize(file_path) > 1024:
                                    files_to_upload.append(file_path)


                        try:
                            os.remove(filepath)
                        except:
                            pass

                        print(f"✅ Extracted {len(files_to_upload)} files")

                    except zipfile.BadZipFile:
                        print(f"⚠️ Not a valid ZIP, using as-is")
                        files_to_upload.append(filepath)
                    except RuntimeError as e:
                        if "password" in str(e).lower():
                            await st.update(font("❌ **Wrong password, or one is needed!**\n\nUse: `/l0 link -e password`"), force=True)
                            task.cleanup()
                            return
                        else:
                            print(f"⚠️ Extract error: {e}, using as-is")
                            files_to_upload.append(filepath)
                else:

                    print(f"ℹ️ Not a ZIP file, using as-is")
                    files_to_upload.append(filepath)
        else:

            files_to_upload = downloaded_files

        if not files_to_upload:
            await st.update(font("❌ **Nothing to send!**"), force=True)
            task.cleanup()
            return




        processed_files = []
        video_extensions = ('.mp4', '.mkv', '.avi', '.webm', '.mov', '.wmv', '.flv', '.m4v')

        for f in files_to_upload:
            if not os.path.exists(f):
                continue

            filename_lower = os.path.basename(f).lower()


            if any(filename_lower.endswith(ext) for ext in video_extensions):
                renamed = ensure_mp4_extension(f)
                processed_files.append(renamed)
            else:

                processed_files.append(f)




        final_files = []
        for f in processed_files:
            if os.path.exists(f):
                file_size = os.path.getsize(f)
                filename_lower = os.path.basename(f).lower()


                is_video = any(filename_lower.endswith(ext) for ext in video_extensions) or filename_lower.endswith('.mp4')

                if is_video and file_size > MAX_FILE_SIZE:
                    await st.update(font(f"✂️ **Cutting a big file into parts...**\n\n📦 {fmt_bytes(file_size)}"), force=True)
                    split_parts = await split_video(f, download_dir, st)
                    final_files.extend(split_parts)
                else:
                    final_files.append(f)

        if not final_files:
            await st.update(font("❌ **No files I can send!**"), force=True)
            task.cleanup()
            return


        final_files = sorted(final_files, key=lambda x: os.path.basename(x).lower())

        task.files = final_files
        task.status = "uploading"




        await st.update(font(f"""
📤 **Sending {len(final_files)} file(s)...**
"""), force=True)


        video_files = [f for f in final_files if os.path.basename(f).lower().endswith(('.mp4', '.mkv', '.avi', '.webm'))]

        if video_files:

            up = Uploader(bot, st, task)
            await up.upload_all()
        else:

            for i, filepath in enumerate(final_files, 1):
                try:
                    filename = os.path.basename(filepath)
                    file_size = os.path.getsize(filepath)

                    await st.update(font(f"""
📤 **Sending...**

📁 `{filename[:40]}...`
📦 {fmt_bytes(file_size)} • File {i}/{len(final_files)}
"""), force=True)

                    await c.send_document(
                        chat_id=cid,
                        document=filepath,
                        caption=font(f"📁 **{filename}**\n📦 {fmt_bytes(file_size)}")
                    )
                    await asyncio.sleep(2)
                except Exception as e:
                    print(f"Document upload error: {e}")


        total = sum(os.path.getsize(f) for f in final_files if os.path.exists(f))

        await st.update(font(f"""
✅ **All done!**

📁 Files: {len(final_files)}
💾 Total: {fmt_bytes(total)}
📦 Unzipped: {'Yes' if extract_mode else 'No'}
🌐 From: {site_name if site_key else 'Direct'}
"""), force=True)

        task.status = "completed"
        asyncio.create_task(delayed_cleanup(task, FILE_CLEANUP_TIME))

    except requests.exceptions.RequestException as e:
        await st.update(font(f"❌ **Download went wrong!**\n\n{str(e)[:100]}"), force=True)
        task.cleanup()
    except Exception as e:
        print(f"Leech error: {e}")
        traceback.print_exc()
        await st.update(font(f"❌ **Something went wrong:** {str(e)[:100]}"), force=True)
        task.cleanup()
