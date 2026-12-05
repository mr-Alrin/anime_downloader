from .access import is_admin, is_owner
from .buttons import kb, primary_btn
from .font import font


def get_help_buttons(user_id):
    rows = [[primary_btn(font("📺 User Commands"), callback_data="help_user")]]

    if is_admin(user_id) or is_owner(user_id):
        rows.append([primary_btn(font("⚔️ Admin Panel"), callback_data="help_admin")])

    if is_owner(user_id):
        rows.append([primary_btn(font("👑 Owner Panel"), callback_data="help_owner")])

    return kb(rows)

HELP_USER = """
📺 **USER COMMANDS**

👨‍💻 **MONITOR & DOWNLOAD**
• /anime NAME - Search anime by name
• /set URL - Monitor anime
• /batch URL S01 Ep 1-7 - Batch download
• /list - View monitored list
• /del NUM - Remove anime
• /website - View monitored with details
• /cancel - Cancel active task

🎬 **PER-ANIME SETTINGS**
• /set_channel ID NAME - Channel for an anime
• /set_thumb NAME - Thumbnail for an anime
• /set_monitor NAME - Monitor on all 3 sites
• /set_rename NAME - Rename template for an anime

📥 **LEECH (Direct Link)**
• /l0 URL - Download & upload
• /l0 URL -e - Download, extract, upload
• /l0 URL -e PASS - Extract with password

🖼️ **THUMBNAILS**
• /thum NAME - Set (reply to image)
• /seethum - View all
• /delthum NAME - Delete

📝 **CAPTION**
• /setcaption - Set custom caption
• /seecaption - View your caption
• /delcaption - Use default caption

🔧 **UTILITY**
• /status - Your status
• /cleanup - Reset your data

💡 Just send any anime URL directly.
"""

HELP_ADMIN = """
⚔️ **ADMIN PANEL**

👮 **USER MANAGEMENT**
• /ban ID - Ban user
• /unban ID - Unban user
• /seeban - View banned

🍱 **BHANDARA COMMAND**
• /free day - Start free access
• /unfree - Stop free access

💎 **PREMIUM CONTROL**
• /pm ID DAYS - Grant premium
• /repm ID - Remove premium
• /pmlist - View premium users
• /npcleanup - Clean non-premium data

📊 **SYSTEM**
• /gstatus - Global status
• /time MIN - Check interval
• /cleanupspace - Clean temp files
• /broadcast - Message all users
• /domain OLD to NEW - Change domain
"""

HELP_OWNER = """
👑 **OWNER PANEL**

👥 **ADMIN MANAGEMENT**
• /admin ID - Add admin
• /radmin ID - Remove admin
• /seeadmin - View admins

📦 **BACKUP & RESTORE**
• /backup - Manual backup
• /update - Start restore mode
• /restore confirm - Apply restore

📊 **SYSTEM**
• /dashboard - Full dashboard
• /reset - Reset database
"""
