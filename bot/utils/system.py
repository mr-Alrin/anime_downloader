








import asyncio
import json
import os
import pickle
import time
import traceback
from datetime import datetime

import psutil
import requests

from bot.config import BACKUP_CHANNEL, BACKUP_DIR, MAX_ZIP_SIZE, SUPPORTED_WEBSITES
from bot.database import db
from .formatting import get_key


def safe_request(url, max_retries=3, timeout=20):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Accept-Encoding": "gzip, deflate",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    }

    for attempt in range(max_retries):
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=timeout,
                verify=False
            )
            response.raise_for_status()
            return response
        except (requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.ChunkedEncodingError,
                ConnectionResetError) as e:
            print(f"⚠️ Request attempt {attempt + 1}/{max_retries} failed: {e}")
            if attempt < max_retries - 1:
                time.sleep(2 * (attempt + 1))
                continue
            raise e
        except Exception as e:
            print(f"❌ Request error: {e}")
            raise e
    return None

def get_system_stats():
    try:
        ram = psutil.virtual_memory()
        disk = psutil.disk_usage('/')
        cpu = psutil.cpu_percent(interval=1)
        return {
            'ram_used': ram.used / (1024**3),
            'ram_total': ram.total / (1024**3),
            'ram_percent': ram.percent,
            'disk_used': disk.used / (1024**3),
            'disk_total': disk.total / (1024**3),
            'disk_percent': disk.percent,
            'cpu_percent': cpu
        }
    except:
        return None




async def create_backup():
    try:
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
        premium_uids = set(db.get('premium_users', {}).keys())
        admin_uids = db.get('admins', set())
        owner_uid = {db.get('owner_id')} if db.get('owner_id') else set()
        all_important_uids = set(premium_uids) | set(admin_uids) | (owner_uid if isinstance(owner_uid, set) else {owner_uid})

        backup_data = {
            'backup_time': timestamp,
            'bot_version': '12.0',
            'owner_id': db.get('owner_id'),
            'admins': list(db.get('admins', set())),
            'banned': list(db.get('banned', set())),
            'premium_users': db.get('premium_users', {}),
            'monitored': {},
            'thumbnails': {},
            'captions': {},
            'users': {}
        }

        for key, data in db.get('monitored', {}).items():
            premium_subs = [s for s in data['subscribers'] if s['user_id'] in all_important_uids]
            if premium_subs:
                backup_data['monitored'][key] = data.copy()
                backup_data['monitored'][key]['subscribers'] = premium_subs

        for uid, thumbs in db.get('thumbnails', {}).items():
            if uid in all_important_uids:
                backup_data['thumbnails'][uid] = thumbs

        for uid, caption in db.get('captions', {}).items():
            if uid in all_important_uids:
                backup_data['captions'][uid] = caption

        for uid, udata in db.get('users', {}).items():
            if uid in all_important_uids:
                backup_data['users'][uid] = udata

        stats = {
            'premium_users': len(premium_uids),
            'total_monitored': len(backup_data['monitored']),
            'total_thumbnails': sum(len(t) for t in backup_data['thumbnails'].values()),
            'total_captions': len(backup_data['captions']),
        }

        backup_files = []
        main_pkl = os.path.join(BACKUP_DIR, f"backup_{timestamp}_data.pkl")
        with open(main_pkl, 'wb') as f:
            pickle.dump(backup_data, f)
        backup_files.append(main_pkl)

        stats_json = os.path.join(BACKUP_DIR, f"backup_{timestamp}_stats.json")
        with open(stats_json, 'w') as f:
            json.dump({
                'backup_time': timestamp,
                'stats': stats,
                'premium_user_ids': list(premium_uids),
                'admin_ids': list(admin_uids)
            }, f, indent=2)
        backup_files.append(stats_json)

        info_txt = os.path.join(BACKUP_DIR, f"backup_{timestamp}_info.txt")
        with open(info_txt, 'w') as f:
            f.write(f"Anime Bot Backup\n")
            f.write(f"================\n")
            f.write(f"Time: {timestamp}\n")
            f.write(f"Premium Users: {stats['premium_users']}\n")
            f.write(f"Monitored: {stats['total_monitored']}\n")
            f.write(f"Thumbnails: {stats['total_thumbnails']}\n")
            f.write(f"Captions: {stats['total_captions']}\n")
        backup_files.append(info_txt)

        zip_files = await create_split_zips(backup_files, timestamp)

        for f in backup_files:
            try:
                os.remove(f)
            except:
                pass

        return zip_files, stats

    except Exception as e:
        print(f"Backup error: {e}")
        traceback.print_exc()
        return [], {}


async def send_backup_to_channel(zip_files, stats, client=None):
    if not zip_files:
        return False

    if BACKUP_CHANNEL is None:
        return False

    if client is None:
        from bot.bot_instance import bot as client

    from bot.utils.font import font

    caption = font(
        "📦 **Backup**\n\n"
        f"💎 Premium Users: {stats.get('premium_users', 0)}\n"
        f"📺 Monitored: {stats.get('total_monitored', 0)}\n"
        f"🖼️ Thumbnails: {stats.get('total_thumbnails', 0)}\n"
        f"📝 Captions: {stats.get('total_captions', 0)}"
    )

    try:
        for zf in zip_files:
            await client.send_document(
                BACKUP_CHANNEL,
                zf,
                caption=caption,
            )
        return True
    except Exception as e:
        print(f"Backup send error: {e}")
        traceback.print_exc()
        return False


async def create_split_zips(files, timestamp):
    import zipfile

    zip_files = []
    part = 1
    current_zip = None
    current_size = 0
    current_zip_path = None

    for file_path in files:
        if not os.path.exists(file_path):
            continue

        file_size = os.path.getsize(file_path)

        if current_zip is None or (current_size + file_size > MAX_ZIP_SIZE):
            if current_zip:
                current_zip.close()
                zip_files.append(current_zip_path)

            current_zip_path = os.path.join(BACKUP_DIR, f"backup_{timestamp}_part{part}.zip")
            current_zip = zipfile.ZipFile(current_zip_path, 'w', zipfile.ZIP_DEFLATED)
            current_size = 0
            part += 1

        current_zip.write(file_path, os.path.basename(file_path))
        current_size += file_size

    if current_zip:
        current_zip.close()
        zip_files.append(current_zip_path)

    return zip_files


async def cleanup_old_backups(bot):
    if BACKUP_CHANNEL is None:
        return
    try:
        two_days_ago = time.time() - (2 * 24 * 60 * 60)
        async for message in bot.get_chat_history(BACKUP_CHANNEL, limit=100):
            if message.document and message.date.timestamp() < two_days_ago:
                try:
                    await message.delete()
                except:
                    pass
            await asyncio.sleep(0.5)
    except Exception as e:
        print(f"Cleanup old backups error: {e}")

def detect_website(url):
    if not url:
        return None, None
    url_lower = url.lower()

    if "raretoonsindia" in url_lower or "rti" in url_lower:
        key = "rareanimes"
    elif "animetoonhindi" in url_lower:
        # RareAnimes' WatchMultiQuality links land on animetoonhindi.com.
        # Must be checked BEFORE "toono" — "animeTOONhindi" contains
        # "toono" as a substring and was mis-detected as Toono.
        key = "rareanimes"
    elif "toono" in url_lower:
        key = "toono"
    elif "animedub" in url_lower:
        key = "animedubhindi"
    else:
        key = None
        for domain in SUPPORTED_WEBSITES:
            if domain in url_lower:
                key = domain
                break

    if not key:
        return None, None
    return key, SUPPORTED_WEBSITES.get(key)

def is_valid_url_for_site(url: str, site_key: str = None) -> bool:
    if not url or not isinstance(url, str):
        return False

    url_lower = url.lower()

    if site_key:
        site_key = site_key.lower()
        if site_key in ["raretoonsindia", "rti"]:
            return "raretoonsindia" in url_lower or "raretoons" in url_lower
        elif site_key == "toono":
            return "toono" in url_lower
        elif site_key == "animedubhindi":
            return "animedubhindi" in url_lower or "animedub" in url_lower
        elif site_key == "gdflix":
            return "gdflix" in url_lower
        return site_key in url_lower


    known_domains = [
        "raretoonsindia", "raretoons", "toono",
        "animedubhindi", "animedub", "gdflix", "codedew"
    ]
    if any(domain in url_lower for domain in known_domains):
        return True


    try:
        from bot.config import SUPPORTED_WEBSITES
        if any(site.lower() in url_lower for site in SUPPORTED_WEBSITES):
            return True
    except Exception:
        pass

    return False

def is_already_monitored(user_id, url):
    key = get_key(url)
    if not key:
        return False, None

    for monitored_key, data in db.get("monitored", {}).items():
        if monitored_key != key or not isinstance(data, dict):
            continue

        subscribers = data.get("subscribers", [])
        for subscriber in subscribers:
            if not isinstance(subscriber, dict):
                continue

            if str(subscriber.get("user_id")) == str(user_id):
                return True, data.get("series_name", "Unknown")

    return False, None
