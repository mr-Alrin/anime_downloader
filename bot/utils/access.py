




import time

from bot.config import COOLDOWN_TIME
from bot.database import db, save_db
from bot.utils.font import font
from pyrogram import enums

user_cooldowns = {}

def check_cooldown(user_id):
    if user_id in user_cooldowns:
        elapsed = time.time() - user_cooldowns[user_id]
        if elapsed < COOLDOWN_TIME:
            return False, int(COOLDOWN_TIME - elapsed)
    return True, 0

def update_cooldown(user_id):
    user_cooldowns[user_id] = time.time()

async def cooldown_check(m):
    uid = m.from_user.id
    if is_owner(uid) or is_admin(uid):
        return True
    can_proceed, remaining = check_cooldown(uid)
    if not can_proceed:
        await m.reply(f"⏳ **Hold On A Sec**\n\nTry again in **{remaining} seconds**")
        return False
    return True

def role(uid):
    if db.get('owner_id') == uid: return "👑 Owner"
    if uid in db.get('admins', set()): return "⚔️ Admin"
    if uid in db.get('banned', set()): return "🚫 Banned"
    return "👤 User"

def is_admin(uid): return uid == db.get('owner_id') or uid in db.get('admins', set())
def is_owner(uid): return uid == db.get('owner_id')




async def check_force_sub(client, user_id):
    return True, None




def is_premium(uid):
    if is_owner(uid) or is_admin(uid):
        return True
    global_expiry = db.get('global_free_expiry', 0)
    if time.time() < global_expiry:
        return True

    if uid not in db.get('premium_users', {}):
        return False

    expiry = db['premium_users'][uid].get('expires', 0)
    if time.time() > expiry:
        del db['premium_users'][uid]
        save_db()
        return False

    return True

def get_premium_days_left(uid):
    if uid not in db.get('premium_users', {}):
        return 0
    expiry = db['premium_users'][uid].get('expires', 0)
    remaining = expiry - time.time()
    if remaining <= 0:
        return 0
    return int(remaining / 86400)

def add_premium(uid, days, granted_by):
    if 'premium_users' not in db:
        db['premium_users'] = {}

    expiry = time.time() + (days * 86400)
    db['premium_users'][uid] = {
        'expires': expiry,
        'granted_by': granted_by,
        'granted_on': time.time(),
        'notified_2h': False,
        'notified_expiry': False,
        'notified_cleanup': False
    }
    save_db()

def remove_premium(uid):
    if uid in db.get('premium_users', {}):
        del db['premium_users'][uid]
        save_db()
        return True
    return False

async def premium_check(m):
    uid = m.from_user.id
    if is_owner(uid) or is_admin(uid):
        return True

    if not is_premium(uid):
        await m.reply(font("""
🚫 <b>You Need Premium To Use This Bot!</b>

<blockquote>This bot is for premium members only. Ask the owner to get premium access.</blockquote>

✅ New episodes on their own • 15 episodes in one batch
✅ Your own caption and pictures • Every quality (360p–1080p)
"""), parse_mode=enums.ParseMode.HTML)
        return False
    return True

def is_banned(uid): return uid in db.get('banned', set())
