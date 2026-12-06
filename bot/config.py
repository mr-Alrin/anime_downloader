


import os
import asyncio
import shutil
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())




API_ID = int(os.getenv("API_ID", "33608516"))
API_HASH = os.getenv("API_HASH", "")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID", "8747031526"))

BOT_USERNAME = None






BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")
THUMB_DIR    = os.path.join(BASE_DIR, "thumbnails")
DB_DIR       = os.path.join(BASE_DIR, "database")
WORKER_DIR   = os.path.join(BASE_DIR, "workers")
BACKUP_DIR   = os.path.join(BASE_DIR, "backups")
DB_FILE      = os.path.join(DB_DIR, "main_db.pkl")

for _d in (DOWNLOAD_DIR, THUMB_DIR, DB_DIR, WORKER_DIR, BACKUP_DIR):
    os.makedirs(_d, exist_ok=True)




def resolve_executable(env_name, candidates):
    configured = os.getenv(env_name)
    if configured and os.path.isfile(configured):
        return configured
    found = shutil.which(candidates[0])
    if found:
        return found
    for name in candidates[1:]:
        found = shutil.which(name)
        if found:
            return found
    if os.name == "nt":
        local = os.getenv("LOCALAPPDATA", "")
        if local:
            for root in (
                os.path.join(local, "Microsoft", "WinGet", "Packages"),
                os.path.join(os.environ.get("ProgramFiles", ""), "aria2"),
            ):
                if os.path.isdir(root):
                    for path in Path(root).rglob(candidates[0] + ".exe"):
                        if path.is_file():
                            return str(path)
    return candidates[0]

ARIA2C_BIN  = resolve_executable("ARIA2C_PATH",  ["aria2c"])
FFMPEG_BIN  = resolve_executable("FFMPEG_PATH",  ["ffmpeg"])
FFPROBE_BIN = resolve_executable("FFPROBE_PATH", ["ffprobe"])




MAX_BATCH              = int(os.getenv("MAX_BATCH", "5"))
MAX_QUEUE              = int(os.getenv("MAX_QUEUE", "20"))
MIN_INTERVAL           = 2
MAX_INTERVAL           = 60
MAX_DOWNLOAD_WORKERS   = int(os.getenv("MAX_DOWNLOAD_WORKERS", "5"))
MAX_UPLOAD_PARALLEL    = int(os.getenv("MAX_UPLOAD_PARALLEL", "3"))
MAX_BATCH_WORKERS      = int(os.getenv("MAX_BATCH_WORKERS", "3"))
TOTAL_WORKERS          = MAX_DOWNLOAD_WORKERS + 1
MAX_FILE_SIZE          = 1.9 * 1024 * 1024 * 1024
MAX_ZIP_SIZE           = 1.9 * 1024 * 1024 * 1024




COOLDOWN_TIME             = 25
PROGRESS_UPDATE_INTERVAL  = 5
FILE_CLEANUP_TIME         = 50
THUMB_INACTIVE_DAYS       = 30
WORKER_STUCK_TIME         = 9000
# 6 Dec 2026: was a hardcoded 420 (7 min) — monitor found a new
# episode, said "Download starting in 7 minutes..." and then waited
# 7 minutes before queuing it. Now 30s by default (env-overridable).
MONITOR_NEW_EP_DELAY      = int(os.getenv("MONITOR_NEW_EP_DELAY", "30"))




BACKUP_CHANNEL = None
BACKUP_TIMES   = [
    {'hour': 1,  'minute': 30},
    {'hour': 13, 'minute': 30},
]


SUPPORTED_WEBSITES = {
    'toono': {
        'patterns': ['toono.in', 'toono.app', 'toono.me'],
        'name': '🎌 Toono',
        'type': 'codedew',
        'has_series': True,
        'has_episode': True
    },
    'rareanimes': {
        'patterns': ['rareanimes.app', 'rareanimes.buzz', 'rareanimes.foo', 'rareanimes.mov', 'rareanimes.com', 'raretoonsindia.me', 'raretoonsindia.in', 'raretoonsindia.com'],
        'name': '🎭 RareAnimes',
        'type': 'rareanimes',
        'has_series': False,
        'has_episode': True
    },
    'animedubhindi': {
        'patterns': ['animedubhindi.me', 'animedubhindi.in', 'links.animedubhindi'],
        'name': '🎬 AnimeDubHindi',
        'type': 'gdflix',
        'has_series': True,
        'has_episode': True
    },
    'gdflix': {
        'patterns': ['gdflix.dev', 'gdflix.app'],
        'name': '📦 GDFlix',
        'type': 'gdflix_direct',
        'has_series': False,
        'has_episode': False
    },
    'swift': {
        'patterns': ['swift.multiquality', 'multiquality.click', 'liptron'],
        'name': '⚡ Swift Player',
        'type': 'swift_direct',
        'has_series': False,
        'has_episode': False
    },
    'codedew': {
        'patterns': ['codedew.com'],
        'name': '🔗 Codedew',
        'type': 'codedew_direct',
        'has_series': False,
        'has_episode': False
    },
    'animesalt': {
        'patterns': ['animesalt.cx'],
        'name': '🧂 AnimeSalt',
        'type': 'animesalt',
        'has_series': True,
        'has_episode': True
    }
}

GDFLIX_INTERMEDIATE_PATTERNS = [
    r"gdflix\.(app|dev)/zfile",
    r"instant\.busycdn\.xyz",
]

GDFLIX_FINAL_PATTERNS = [
    r"aws-eu\.online",
    r"awscdn\.rest",
    r"video-downloads\.googleusercontent\.com",
    r"\.workers\.dev/[a-f0-9]{50,}",
    r"pub-[a-f0-9]+\.r2\.dev",
]
