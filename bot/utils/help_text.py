from .access import is_admin, is_owner
from .buttons import kb, primary_btn, success_btn, danger_btn, default_btn
from .font import font


def get_start_buttons():
    """Start menu buttons (6 Dec 2026, user asked): About + Channels
    in green (SUCCESS), Close in red (DANGER) — one row each. The old
    User Commands / Admin Panel / Owner Panel buttons are gone from
    /start; /help still shows them via get_help_buttons()."""
    return kb([
        [
            success_btn(font("About"), callback_data="show_about"),
            success_btn(font("Channels"), callback_data="show_channels"),
        ],
        [danger_btn(font("Close"), callback_data="anime_close")],
    ])


ABOUT_TEXT = """
›› Community: <a href="https://t.me/ohk_shit">Ohk Shit</a>
›› Updates Channel: <a href="https://t.me/ohk_shit">Click Here</a>
›› Owner: Alrin @dr_nginx
›› Language: Python 3
›› Library: Pyrogram v2
›› Database: Mongo DB
›› Developer: <a href="https://t.me/dr_nginx">Lula Coder</a>
"""

CHANNELS_TEXT = """
›› Community: <a href="https://t.me/ohk_shit">Ohk Shit</a>
›› Updates Channel: <a href="https://t.me/ohk_shit">Click Here</a>

Tap a link to open the channel.
"""


def get_help_buttons(user_id):
    rows = [[primary_btn(font("📺 User Commands"), callback_data="help_user")]]

    if is_admin(user_id) or is_owner(user_id):
        rows.append([primary_btn(font("⚔️ Admin Panel"), callback_data="help_admin")])

    if is_owner(user_id):
        rows.append([primary_btn(font("👑 Owner Panel"), callback_data="help_owner")])

    return kb(rows)

HELP_USER = """
📺 **What You Can Do**

🔍 **Find & Follow Anime**
• /anime NAME - Look up an anime by its name
• /links NAME - Find an anime's links on all sites
• /set URL - Keep an eye on an anime
• /batch URL S01 Ep 1-7 - Grab a bunch of episodes at once
• /list - See everything you're following
• /del NUM - Stop following an anime
• /website - See what you're following, with details
• /cancel - Stop the task that's running
• /cancel all - Stop all your tasks and pause auto-download

🎬 **Your Anime's Own Settings**
• /set_channel ID NAME - Pick a channel for an anime
• /set_thumb NAME - Pick a picture for an anime
• /set_monitor NAME - Follow an anime on all 3 sites
• /set_rename NAME - Pick a name style for an anime

📥 **Direct Links**
• /l0 URL - Get the file & send it to you
• /l0 URL -e - Get it, unpack it, send it
• /l0 URL -e PASS - Unpack it with a password

🖼️ **Pictures**
• /thum NAME - Set one (reply to a photo)
• /seethum - See all of them
• /delthum NAME - Remove one

📝 **Captions**
• /setcaption - Make your own caption
• /seecaption - See your caption
• /delcaption - Go back to the normal caption

🔧 **Handy Stuff**
• /status - How you're doing
• /cleanup - Wipe your saved stuff

💡 Tip: just paste any anime link here.
"""

HELP_ADMIN = """
⚔️ **Admin Tools**

👮 **People**
• /ban ID - Block a user
• /unban ID - Let a user back in
• /seeban - See who's blocked

🍱 **Free Access**
• /free day - Turn on free access
• /unfree - Turn off free access

💎 **Premium**
• /pm ID DAYS - Give someone premium
• /repm ID - Take premium away
• /pmlist - See premium users
• /npcleanup - Clear data of non-premium users

📊 **The Bot Itself**
• /gstatus - How the bot is doing overall
• /time MIN - Set how often it checks
• /cleanupspace - Clear temp files
• /broadcast - Send a message to all users
• /domain OLD to NEW - Move to a new domain
"""

HELP_OWNER = """
👑 **Owner Tools**

👥 **Admins**
• /admin ID - Make someone an admin
• /radmin ID - Remove an admin
• /seeadmin - See the admins

📦 **Backup & Bring Back**
• /backup - Save a backup by hand
• /update - Get ready to bring a backup back
• /restore confirm - Bring the backup back

📊 **The Bot Itself**
• /dashboard - See everything at a glance
• /reset - Wipe the database
"""
