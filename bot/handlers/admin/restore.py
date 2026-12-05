
import asyncio
import os
import pickle
import shutil
import sys
import time
import traceback

from pyrogram import filters

from bot.bot_instance import bot
from bot.config import BACKUP_DIR, DB_FILE
from bot.database import db, save_db
from bot.utils import fmt_bytes, is_owner
from bot.utils.buttons import danger_btn, kb, success_btn
from bot.utils.font import font


@bot.on_message(filters.document & filters.private)
async def handle_restore_files(c, m):
    uid = m.from_user.id


    if uid not in db.get('restore_mode', {}) or not db['restore_mode'][uid].get('active'):
        return

    if not is_owner(uid):
        return


    started = db['restore_mode'][uid].get('started', 0)
    if time.time() - started > 3600:
        del db['restore_mode'][uid]
        save_db()
        return await m.reply(font("❌ **Restore mode expired** (1 hour timeout)\n\nUse `/update` again to restart."))

    file_name = m.document.file_name


    if not file_name.endswith('.zip'):
        return await m.reply(font("❌ Only ZIP files accepted!\n\nSend the backup ZIP files."))

    msg = await m.reply(font("📥 **Downloading...**"))

    try:

        file_path = await m.download(file_name=os.path.join(BACKUP_DIR, file_name))


        import zipfile
        try:
            with zipfile.ZipFile(file_path, 'r') as z:
                file_list = z.namelist()

                if not any('_data.pkl' in fname or '_stats.json' in fname for fname in file_list):
                    os.remove(file_path)
                    return await msg.edit(font("❌ **Not a valid backup file!**\n\nThis ZIP doesn't contain backup data."))
        except zipfile.BadZipFile:
            os.remove(file_path)
            return await msg.edit(font("❌ **Corrupted ZIP file!**\n\nPlease send a valid backup file."))

        db['restore_mode'][uid]['files'].append({
            'name': file_name,
            'path': file_path,
            'size': os.path.getsize(file_path)
        })
        save_db()

        count = len(db['restore_mode'][uid]['files'])

        await msg.edit(font(f"""✅ **Received!**

📦 {file_name}
💾 {fmt_bytes(os.path.getsize(file_path))}

━━━━━━━━━━━━━━━━━━━━━━
📊 Total Files: {count}

{"📤 Send more or `/restore confirm`" if count >= 1 else ""}
━━━━━━━━━━━━━━━━━━━━━━
"""))

    except Exception as e:
        await msg.edit(font(f"❌ Error: {str(e)[:100]}"))


@bot.on_message(filters.command("restore"))
async def cmd_restore(c, m):
    global db

    if not is_owner(m.from_user.id):
        return await m.reply(font("❌ Owner only"))

    uid = m.from_user.id

    if uid not in db.get('restore_mode', {}) or not db['restore_mode'][uid].get('active'):
        return await m.reply(font("❌ Not in restore mode!\n\nUse `/update` first."))

    files = db['restore_mode'][uid].get('files', [])

    if not files:
        return await m.reply(font("❌ No files received!\n\nSend backup ZIP files first."))


    if len(m.command) < 2 or m.command[1].lower() != 'confirm':
        files_list = "\n".join([f"• {f['name']}" for f in files])

        btns = [
            [success_btn(font("✅ CONFIRM"), callback_data="restore_yes")],
            [danger_btn(font("❌ Cancel"), callback_data="restore_no")]
        ]

        return await m.reply(font(f"""⚠️ **CONFIRM RESTORE**

━━━━━━━━━━━━━━━━━━━━━━
📦 Files: {len(files)}
━━━━━━━━━━━━━━━━━━━━━━
{files_list}

━━━━━━━━━━━━━━━━━━━━━━
⚠️ Current data will be REPLACED!
━━━━━━━━━━━━━━━━━━━━━━
"""), reply_markup=kb(btns))


    else:
        msg = await m.reply(font("⏳ **Processing restore...**"))

        try:
            import zipfile


            extracted_files = []
            for f in files:
                with zipfile.ZipFile(f['path'], 'r') as zip_ref:
                    zip_ref.extractall(BACKUP_DIR)
                    extracted_files.extend(zip_ref.namelist())


            pkl_file = None
            for fname in extracted_files:
                if fname.endswith('_data.pkl'):
                    pkl_file = os.path.join(BACKUP_DIR, fname)
                    break

            if not pkl_file or not os.path.exists(pkl_file):
                raise Exception("No database file found in backup!")


            emergency = os.path.join(BACKUP_DIR, f"emergency_{int(time.time())}.pkl")
            try:
                shutil.copy2(DB_FILE, emergency)
            except:
                pass


            with open(pkl_file, 'rb') as f:
                new_db = pickle.load(f)

            old_owner = db.get('owner_id')

            db.clear()
            db.update(new_db)
            db['owner_id'] = old_owner

            if isinstance(db.get('admins'), list):
                db['admins'] = set(db['admins'])
            if isinstance(db.get('banned'), list):
                db['banned'] = set(db['banned'])

            if 'admins' not in db:
                db['admins'] = set()
            if 'banned' not in db:
                db['banned'] = set()
            if 'users' not in db:
                db['users'] = {}
            if 'monitored' not in db:
                db['monitored'] = {}
            if 'thumbnails' not in db:
                db['thumbnails'] = {}
            if 'thumb_last_used' not in db:
                db['thumb_last_used'] = {}
            if 'captions' not in db:
                db['captions'] = {}
            if 'premium_users' not in db:
                db['premium_users'] = {}
            if 'master_unlocked' not in db:
                db['master_unlocked'] = set()
            if 'settings' not in db:
                db['settings'] = {'default_interval': 3}

            if 'restore_mode' in db:
                del db['restore_mode']

            save_db()


            for f in files:
                try:
                    os.remove(f['path'])
                except:
                    pass
            for fname in extracted_files:
                try:
                    os.remove(os.path.join(BACKUP_DIR, fname))
                except:
                    pass

            await msg.edit(font(f"""✅ **RESTORE COMPLETE!**

━━━━━━━━━━━━━━━━━━━━━━
👥 Users: {len(db.get('users', {}))}
📺 Monitored: {len(db.get('monitored', {}))}
💎 Premium: {len(db.get('premium_users', {}))}
🎁 Referrals: {len(db.get('referrals', {}))}

━━━━━━━━━━━━━━━━━━━━━━
🔄 Restarting in 5 seconds...
━━━━━━━━━━━━━━━━━━━━━━
"""))

            await asyncio.sleep(5)
            os.execl(sys.executable, sys.executable, *sys.argv)

        except Exception as e:
            await msg.edit(font(f"❌ **Failed!**\n\n{str(e)[:200]}"))
            traceback.print_exc()

@bot.on_callback_query(filters.regex(r"^restore_"))
async def cb_restore(c, q):
    global db

    if not is_owner(q.from_user.id):
        return await q.answer(font("❌ Owner only"), show_alert=True)

    uid = q.from_user.id

    if q.data == "restore_no":

        if uid in db.get('restore_mode', {}):
            for f in db['restore_mode'][uid].get('files', []):
                try:
                    os.remove(f['path'])
                except:
                    pass
            del db['restore_mode'][uid]
            save_db()

        return await q.message.edit(font("❌ **Cancelled**"))


    await q.message.edit(font("⏳ **Processing...**"))

    try:
        import zipfile

        files = db['restore_mode'][uid]['files']


        extracted_files = []
        for f in files:
            with zipfile.ZipFile(f['path'], 'r') as zip_ref:
                zip_ref.extractall(BACKUP_DIR)
                extracted_files.extend(zip_ref.namelist())


        pkl_file = None
        for fname in extracted_files:
            if fname.endswith('_data.pkl'):
                pkl_file = os.path.join(BACKUP_DIR, fname)
                break

        if not pkl_file or not os.path.exists(pkl_file):
            raise Exception("No database file found in backup!")


        emergency = os.path.join(BACKUP_DIR, f"emergency_{int(time.time())}.pkl")
        try:
            shutil.copy2(DB_FILE, emergency)
        except:
            pass


        with open(pkl_file, 'rb') as f:
            new_db = pickle.load(f)


        old_owner = db.get('owner_id')

        db.clear()
        db.update(new_db)
        db['owner_id'] = old_owner

        if isinstance(db.get('admins'), list):
            db['admins'] = set(db['admins'])
        if isinstance(db.get('banned'), list):
            db['banned'] = set(db['banned'])
        if isinstance(db.get('master_unlocked'), list):
            db['master_unlocked'] = set(db['master_unlocked'])

        if 'admins' not in db:
            db['admins'] = set()
        if 'banned' not in db:
            db['banned'] = set()
        if 'users' not in db:
            db['users'] = {}
        if 'monitored' not in db:
            db['monitored'] = {}
        if 'thumbnails' not in db:
            db['thumbnails'] = {}
        if 'thumb_last_used' not in db:
            db['thumb_last_used'] = {}
        if 'captions' not in db:
            db['captions'] = {}
        if 'premium_users' not in db:
            db['premium_users'] = {}
        if 'settings' not in db:
            db['settings'] = {'default_interval': 3}

        if 'restore_mode' in db:
            del db['restore_mode']

        save_db()


        for f in files:
            try:
                os.remove(f['path'])
            except:
                pass
        for fname in extracted_files:
            try:
                os.remove(os.path.join(BACKUP_DIR, fname))
            except:
                pass

        await q.message.edit(font(f"""✅ **RESTORE COMPLETE!**

━━━━━━━━━━━━━━━━━━━━━━
👥 Users: {len(db.get('users', {}))}
📺 Monitored: {len(db.get('monitored', {}))}
💎 Premium: {len(db.get('premium_users', {}))}

━━━━━━━━━━━━━━━━━━━━━━
🔄 Restarting in 5 seconds...
━━━━━━━━━━━━━━━━━━━━━━
"""))

        await asyncio.sleep(5)
        os.execl(sys.executable, sys.executable, *sys.argv)

    except Exception as e:
        await q.message.edit(font(f"❌ **Failed!**\n\n{str(e)[:200]}"))
        traceback.print_exc()
