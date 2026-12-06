


import asyncio
import os, time, uuid, pickle, shutil, re
from collections import deque
from bot.config import (
    OWNER_ID, DB_FILE, WORKER_DIR, MAX_QUEUE,
    DOWNLOAD_DIR, THUMB_DIR, DB_DIR, BACKUP_DIR,
    MAX_DOWNLOAD_WORKERS, MAX_UPLOAD_PARALLEL, MAX_BATCH_WORKERS
)



db = {
    'owner_id': OWNER_ID,
    'admins': set(),
    'banned': set(),
    'users': {},
    'monitored': {},
    'thumbnails': {},
    'thumb_last_used': {},
    'settings': {'default_interval': 3},
    'premium_users': {},
    'captions': {},
    'rename_rules': {},
    'metadata': {},
    'channels': {}
}

task_queue = deque(maxlen=MAX_QUEUE)
active_tasks = {}
active_downloads = {}
worker_status = {}







download_semaphore = asyncio.Semaphore(MAX_DOWNLOAD_WORKERS)
upload_semaphore = asyncio.Semaphore(MAX_UPLOAD_PARALLEL)
batch_semaphore = asyncio.Semaphore(MAX_BATCH_WORKERS)
queue_lock = asyncio.Lock()

_sf = False
_rf = False

def load_db():
    global db
    try:
        if os.path.exists(DB_FILE):
            with open(DB_FILE, 'rb') as f:
                loaded = pickle.load(f)
                db.update(loaded)

        if db['owner_id'] is None:
            db['owner_id'] = OWNER_ID

        if 'thumb_last_used' not in db:
            db['thumb_last_used'] = {}
        if 'captions' not in db:
            db['captions'] = {}
        if 'premium_users' not in db:
            db['premium_users'] = {}

        if 'global_free_expiry' not in db:
            db['global_free_expiry'] = 0

        if isinstance(db.get('admins'), list):
            db['admins'] = set(db['admins'])
        if isinstance(db.get('banned'), list):
            db['banned'] = set(db['banned'])

    except Exception as e:
        print(f"DB Load Error: {e}")

def save_db():
    try:
        with open(DB_FILE, 'wb') as f:
            pickle.dump(db, f)
    except Exception as e:
        print(f"DB Save Error: {e}")




class Task:
    def __init__(self, user_id, chat_id, content_type, content_key, url):
        self.task_id = f"task_{user_id}_{int(time.time())}_{uuid.uuid4().hex[:6]}"
        self.cancel_id = uuid.uuid4().hex[:6]
        self.user_id = user_id
        self.chat_id = chat_id
        self.content_type = content_type
        self.content_key = content_key
        self.url = url
        self.directory = os.path.join(WORKER_DIR, self.task_id)
        self.files = []
        self.status = "pending"
        self.created_at = time.time()
        self.subscribers = [{'user_id': user_id, 'chat_id': chat_id}]
        self.series_name = "Unknown"
        self.series_slug = None
        self.episode = 0
        self.season = None
        self.is_movie = False
        self.channel_only = False
        self.anime_channel_id = None
        self.channel_name = None
        # Delivery choice (6 Dec 2026): 'dm' | 'channel' | 'both', set
        # when the user picks where to send it (/anime, direct link,
        # /batch). None = old behaviour (monitor, leech, anything that
        # never asks): channel_only + per-anime channel lookup decide.
        self.delivery_mode = None

        # Quality top-up (6 Dec 2026): this task exists only to fetch
        # qualities the source added after the episode was first
        # delivered. process_task skips the episode-level file-store
        # short-circuit for it, Downloader skips qualities that are
        # already in the channel, and it never runs the cross-source
        # fallback chain (AnimeSalt would re-post stored qualities).
        self.topup = False
        # Set by Downloader when the source page offers only qualities
        # that are already stored: nothing new to fetch.
        self.topup_nothing_new = False


        self.batch_mode = False
        self.current_episode = 0
        self.total_episodes = 0
        self.swift_url = None
        self.available_qualities = []


        self.cancelled = False
        self.active_process = None
        self.status_obj = None

        os.makedirs(self.directory, exist_ok=True)

    def add_subscriber(self, user_id, chat_id):
        if not any(s['user_id'] == user_id for s in self.subscribers):
            self.subscribers.append({'user_id': user_id, 'chat_id': chat_id})

    def cancel(self):
        self.cancelled = True
        self.status = "cancelled"


        if self.active_process:
            try:
                self.active_process.terminate()
            except:
                pass
            try:
                self.active_process.kill()
            except:
                pass
            self.active_process = None

    def cleanup(self):
        try:
            if os.path.exists(self.directory):
                shutil.rmtree(self.directory)
        except:
            pass

def get_content_key(url, series_name=None, episode=None):
    if "/movies/" in url:
        match = re.search(r'/movies/([^/]+)', url)
        return f"movie_{match.group(1)}" if match else f"movie_{hash(url)}"
    elif "/episode/" in url:
        match = re.search(r'/episode/([^/]+)', url)
        return f"episode_{match.group(1)}" if match else f"ep_{hash(url)}"
    elif "/series/" in url and episode:
        match = re.search(r'/series/([^/]+)', url)
        key = match.group(1) if match else hash(url)
        return f"series_{key}_ep{episode}"
    elif "swift.multiquality" in url:
        return f"swift_{hash(url)}"
    return f"url_{hash(url)}"

def add_to_queue(task_type, task, status, episodes=None):
    if len(task_queue) >= MAX_QUEUE:
        return False, "Queue full"


    task.status_obj = status

    item = {'type': task_type, 'task': task, 'status': status}
    if episodes:
        item['episodes'] = episodes

    task_queue.append(item)
    active_downloads[task.task_id] = task

    return True, f"Queued (Position: {len(task_queue)})"
