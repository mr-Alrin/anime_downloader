"""Every command the bot answers to — one shared list (6 Dec 2026).

The three free-text handlers (input.py handle_text_input + auto_url_handler,
anime.py anime_text_input) must NOT swallow commands: Pyrogram's dispatcher
stops after the first matching handler in a group, so a command missing from
their `~filters.command(...)` exclusion list never reaches its own handler.
That is exactly how /log, /help and /pm_remov were silently eaten.

ALL_COMMANDS is the union of:
- every command in main.py's set_bot_commands menu (47), and
- 'validate' (kept even though no handler for it was found — a stray
  /validate must not fall into the free-text handlers either).
'repm' is a real handler command (alias of /pm_remov) and is in the
menu too, so it is counted in the 47, not listed separately here.

Keep this list in sync with main.py when a command is added or removed.
"""

ALL_COMMANDS = [
    "admin",
    "anime",
    "backup",
    "ban",
    "batch",
    "broadcast",
    "cancel",
    "cleanup",
    "cleanupspace",
    "dashboard",
    "del",
    "delcaption",
    "delthum",
    "domain",
    "free",
    "gstatus",
    "help",
    "l0",
    "list",
    "links",
    "log",
    "npcleanup",
    "pm",
    "pm_remov",
    "pmlist",
    "radmin",
    "repm",
    "reset",
    "restore",
    "seeadmin",
    "seeban",
    "seecaption",
    "seethum",
    "set",
    "set_channel",
    "set_monitor",
    "set_rename",
    "set_thumb",
    "setcaption",
    "start",
    "status",
    "thum",
    "time",
    "unban",
    "unfree",
    "update",
    "validate",
    "website",
]

__all__ = ["ALL_COMMANDS"]
