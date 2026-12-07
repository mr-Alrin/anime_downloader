# Anime Auto Downloader v12.0 — Refactored

## Fixed — 6 Dec 2026 (per-user channels/thumbs/rename + monitor delay + menu + pid guard)

- **Per-user settings (the big one).** Per-anime settings were GLOBAL by slug (`db['channels'][slug]` etc.): the owner set a channel for Black Clover / Naruto / Blue Box, and when a premium user requested the same anime the file went to the OWNER's channel. Now every user has their own settings in `bot/utils/anime_settings.py`:
  - `db['user_channels'][str(uid)][slug]`, `db['user_thumbnails'][str(uid)][slug]`, `db['user_rename_rules'][str(uid)][slug]`.
  - `resolve_anime_channel()`, `anime_channel()`, `anime_thumb_path()`, `anime_rename()`, `resolve_anime_settings()` all take `user_id=None`. Lookup: the requester's own dict FIRST; if the requester is the owner, the legacy global dicts are also checked as a safety net. A non-owner who never set a channel gets `None` (DM fallback) — never the owner's channel.
  - `migrate_legacy_settings()` runs lazily once per process on first helper access: moves the owner's legacy slug-keyed entries into his user dicts (only where he has no entry yet) and clears the moved legacy keys. Skips entirely if `owner_id` is None. It deliberately does NOT touch the two older per-user systems that share the same legacy dict names: generic custom thumbs (`db['thumbnails'][uid][name] = file_id`) and strip-rule lists (`db['rename_rules'][uid] = [...]`) — migration only moves per-anime entries (`{file_id, path, name}` dicts / template strings).
  - Thumbnails are now per-user files: `anime_<uid>_<slug>.jpg` in `THUMB_DIR` (`anime.py` photo handler); `anime_thumb_path()` checks the per-user file first, then the per-user entry, then (owner only) the legacy `anime_<slug>.jpg`.
  - All call sites pass the requester's id: handlers use `m.from_user.id` (`anime.py` incl. `/anime` queue flow which now also carries `anime_channel_id`/`channel_name` on the task, `batch.py`, `urls.py` incl. `_set_task_channel()` which defaults to `task.user_id`); workers use `task.user_id` (`uploader.py` channel/rename lookups, per-subscriber thumb in `upload_all`; `channel_upload.py` rename uses the task REQUESTER; `batch.py` `needs_channel` check; `tasks.py` file-store channel check). `monitor.py` resolves the channel per subscriber inside the subscriber loop and sets `channel_only`/`anime_channel_id`/`channel_name` from THAT subscriber's settings, so a new episode goes to each subscriber's own channel.
  - `destination_display(task)` resolves via `task.user_id`.
  - Custom caption was already per-user (`db['captions'][user_id]` in `captions.py`) — unchanged.
  - Verified by isolated stdlib-only test (`/tmp/test_per_user_settings.py`): two users, same slug, each get their own channel/rename; a stranger gets None everywhere (incl. thumbs); migration moves the owner's 3 legacy entries, clears legacy channels, leaves generic thumbs + strip-rule lists untouched, and skips when `owner_id` is None. All 28 checks pass.
- **Monitor delay 7 min → 30 s.** `MONITOR_NEW_EP_DELAY` was a hardcoded `420` in `bot/config.py`; the monitor said "Download starting in 7 minutes..." and slept 7 min before queuing. Now `int(os.getenv("MONITOR_NEW_EP_DELAY", "30"))` and the message shows the real delay ("30 seconds" / "N minutes").
- **Worker default:** `MAX_UPLOAD_PARALLEL` default `5` → `3` in `bot/config.py` (2-CPU VPS was saturating). NOTE: the VPS `.env` overrides these — update `MAX_UPLOAD_PARALLEL=3` (and optionally `MONITOR_NEW_EP_DELAY=30`) in `.env` too, or the new defaults won't apply.
- **`/pm_remov` alias.** `premium.py` repm handler is now `filters.command(["repm", "pm_remov"])`; usage text says `/pm_remov`. `/pm`, `/free`, `/unfree` unchanged.
- **Full command menu.** `main.py` `set_bot_commands` now lists all 44 real commands found by grepping `filters.command` across `bot/handlers` (was 16): + delcaption, seecaption, del, time, dashboard, delthum, seethum, cleanup, free, unfree, pm, pm_remov, pmlist, admin, radmin, seeadmin, reset, ban, unban, seeban, npcucleanup, gstatus, cleanupspace, broadcast, backup, restore, update, domain. All descriptions via `font()` (Gearscript), as before.
- **Single-process guard.** `main.py`: after `load_db()`, before `client.start()`, checks `bot.pid` in `BASE_DIR`; if that PID is alive (`os.kill(pid, 0)`) it prints an error and `sys.exit(1)`; otherwise writes the current PID. On clean shutdown after `idle()` the pid file is removed (best effort). A stale PID (dead process, e.g. after `pkill -9`) never blocks a restart. This stops the duplicate-bot freezes seen 5–6 Dec 2026 (two processes fighting over one session + DB).

## Fixed — 6 Dec 2026 (nav buttons still 2 rows in /anime flow + /log + channel progress)

- **Nav buttons STILL two rows (user reported 6 Dec 17:16 IST, screenshot of the EPISODES prompt for Iruma-kun S2).** Root cause: `_nav_kb()` was fixed, but five places in `bot/handlers/users/anime.py` built nav rows inline with `[Back, Home]` + `[Help, Close]` in two rows, bypassing it: `_ask_season`, `_ask_episodes`, search "Pick Anime", monitor "Pick Anime", and the callback re-pick "Pick Anime". Fixed with a new module helper `_nav_row()` returning the single row `[Back (DEFAULT), Close (DANGER)]`; `_nav_kb()` now builds from it too, and all five spots use `[_nav_row()]`. Selection rows (season/episode/candidate buttons) unchanged. Grep confirmed no other inline `[Back, Home]` / `[Help, Close]` block exists anywhere in the codebase (only `_nav_kb()`'s opt-in params and the `anime_back`/`anime_home`/`anime_help`/`anime_close` callback handlers remain, behaviour unchanged). `get_help_buttons()` / start menu (About/Channels/Close) untouched.
- **New `/log` command (owner/admin only).** `bot/handlers/admin/maintenance.py`: `cmd_log` reads the tail of `BASE_DIR/bot.log` (last 64 KB, last 25 lines), replies in a monospace code block, HTML-escaped, truncated to ~3500 chars so it fits one Telegram message. Missing/empty log replies "No log yet". No pagination. Added `BotCommand("log", ...)` to the menu in `main.py` (44 → 45 commands).
- **Channel progress (user asked).** Progress used to show only in the requester's DM. New `_ChannelMirror` in `bot/services/workers/tasks.py` wraps the DM `Status` inside `process_task`: when the task's destination is a set channel (`task.channel_only` + `task.anime_channel_id`), every progress update is mirrored to a second Status message in that channel (same `PROGRESS_UPDATE_INTERVAL` throttle, created lazily on the first update so file-store cache hits — which return before any update — never flash a message). On success the channel message is DELETED (the posted videos are the record, channel stays clean); on failure it is edited to a one-line failed note and left. `send()` stays DM-only and the batch summary stays DM-only, so no spam: one transient message per episode task (batch episodes each get their own). Every channel call is guarded in try/except so a channel hiccup can never break the upload. Note: the mirror triggers on the flags set at queue time; the uploader's late channel resolution at upload time is NOT mirrored (DM-only in that edge case).
- Verified by isolated stdlib-only test (`/tmp/test_nav_log_channel.py`): `_nav_row()` is exactly `[Back, Close]`; the `/log` tail logic returns the last 25 lines and truncates long output keeping the tail end; no inline two-row nav remains; menu is 45 commands; mirror is lazy, guarded, DM-only `send()`, delete-on-success. All 21 checks pass. `py_compile` OK on all changed files.

## Fixed — 5 Dec 2026 (nav buttons: only Back + Close)

- User asked (5 Dec 2026): the CHANNEL SET / error screens showed Back, Home, Help, Close — remove Home and Help, only Back + Close. `_nav_kb()` in `anime.py` now defaults `home=False, help_btn=False`; all 21 call sites use `_nav_kb()` with no args, so every such screen is now Back + Close only.

## Fixed — 6 Dec 2026 (start menu: About/Channels instead of User/Admin/Owner)

- `/start` no longer shows User Commands / Admin Panel / Owner Panel buttons. New `get_start_buttons()`: [About] [Channels] in green (SUCCESS) on one row, [Close] in red (DANGER) below. `/help` still shows the old panels via `get_help_buttons()`.
- About screen uses the user's exact text with hyperlinked words (no raw URLs): Community 'Ohk Shit' and Updates 'Click Here' link to https://t.me/ohk_shit, Owner 'Alrin @dr_nginx' is a plain @mention (blue/clickable — `font()` protects mentions). Channels screen lists Community + Updates Channel links. Back returns to the start menu (single-row Back + Close).
- Reference checked 6 Dec 2026: @slave_purifier_bot's /start is itself a channels list (Anime/Movies/Webseries/Adult/Manhwa/Community/Developer lines, words hyperlinked, no raw t.me URLs, lines 2–7 in a blockquote, buttons only 'Back' + 'home' in one row). This bot keeps the user's requested separate About/Channels buttons; the link style (hyperlinked words, @mention developer) matches.

## Fixed — 6 Dec 2026 (thumbnail disappearing + buttons 2 lines + SENT TO channel name)

- **Thumbnail gayab:** two causes. (1) `upload_to_user()` deleted the thumb file after EVERY upload — including the persistent per-anime `/set_thumb` file — so the next episode had no thumb and fell back to a video frame that sometimes failed. Persistent thumbs are now never deleted; only temp `auto_`/`dl_` thumbs are removed. (2) `make_thumb()` only tried a frame at 5s; it now retries at 30s and 1s.
- **Buttons 2 lines:** `_nav_kb()` put Back and Close in separate rows. All nav buttons (Back/Home/Help/Close, whichever are enabled) now go in a single row — with the current defaults that's one row: [Back] [Close].
- **SENT TO showed '1 users':** completion messages now show the channel NAME as a clickable link (`t.me/c/<id>`) when the upload went to a set channel, via new `destination_display()` in `anime_settings.py` (used in `tasks.py` and `batch.py`); DM uploads still show the user count. `Status.update()` gained an optional `parse_mode` so the link renders.

## Fixed — 6 Dec 2026 (/set_channel accepted channels the bot was not admin in)

- Big bug found by the user: `/set_channel` said "CHANNEL SET" even when the bot was never added to that channel as admin (Ranma channel), so uploads silently fell back to DM and nobody knew why. `cmd_set_channel()` now verifies FIRST with `get_chat_member(channel_id, bot_id)`: if the bot is not an administrator/owner it refuses with "Bot Is Not Admin", and if the bot is not in the channel at all (or the ID is wrong) it refuses with "Cannot Reach Channel". The channel is only saved after this check passes.

## Fixed — 6 Dec 2026 (/website showed UNKNOWN for monitors)

- `/website` showed `UNKNOWN` next to every `/set_monitor` anime: those entries store `site_key='multi'` (multi-source: Toono + RareAnimes + AnimeSalt), but `SUPPORTED_WEBSITES` has no 'multi' key, so the list fell back to '🔗 Unknown'. Cosmetic only — monitoring itself worked. `cmd_website()` now shows '🔀 Multi (Toono + RareAnimes + AnimeSalt)' for multi-source monitors.

## Fixed — 5 Dec 2026 (direct link -> set channel, not DM)

- Direct link (Toono etc.) sent to the bot went to DM even when a channel was set: the URL handler created tasks with NO channel info (unlike the AnimeSalt/RareAnimes branches, which resolved the channel). New helper `_set_task_channel()` in `urls.py` now runs for Toono series/episode/movie links and the RareAnimes fallback — it resolves the channel from the title AND the URL slug. The URL slug matters for Ranma: Toono's title is 'Ranma ½' (slug 'ranma-1-2') but the channel was set as 'Ranma Half', so title-only matching failed; the episode URL '.../episode/ranma-half-1x10/' carries the matching slug 'ranma-half'. The uploader also now tries `task.series_slug` first when resolving the channel.

## Fixed — 5 Dec 2026 (channel: all qualities, not just 720p)

- Channel only ever got 720p even when 3 qualities were downloaded: `_upload_to_channel()` skipped every file except the single "preferred" one (`QUALITY_PREFERENCE = ["720p", "1080p", "480p", "360p"]`, 720p first). The skip is removed — the uploader calls `_upload_to_channel()` once per downloaded file, so 720p + 1080p + 480p all go to the channel now, each with its own caption and its own file-store entry. (If a source only downloads one quality, the channel still only gets that one — that is a download-side limit, not a channel limit.)

## Fixed — 5 Dec 2026 (channel caption format + blue @ohk_shit)

- Channel caption is now the user's format: `Episode :- 08` / `🗣 Language :- Hindi Dub` / `🟡 Quality :- 2160p [4k]` / divider / `powered by : @ohk_shit` (box format retired). 2160p gets a `[4k]` label; episode is zero-padded to 2 digits.
- `@ohk_shit` is now blue/clickable: the problem was `font()` (Gearscript) converting `@ohk_shit` into small-caps unicode, which Telegram does not link. `font()` now protects `@mentions` from conversion (same as URLs / HTML tags / commands), and the channel send uses `parse_mode=HTML` so `<b>powered by</b>` is actually bold. Same parse_mode added to the file-store DM send in `tasks.py`.

## Fixed — 5 Dec 2026 (batch -> set channel + file-store)

- **Batch -> set channel, guaranteed:** `/batch` was not reliably sending to the set channel. Causes found: (1) `anime_settings.py` defined `anime_channel()` TWICE — the second (exact-slug-only) definition overwrote the first (fuzzy `resolve_anime_channel`), so long finder titles never matched; the duplicate is removed, `anime_channel()` is now the resolve-based one. (2) A batch task carried no channel info at all — upload depended on fuzzy name matching at upload time. Now `/batch` resolves the channel from the series title/slug when the batch is queued, sets `task.channel_only=True` + `task.anime_channel_id`, and `process_batch()` copies both to every episode task; the queued message now shows the destination channel (or "Not set — will go to DM"). The uploader already used `anime_channel_id` as a fallback when name lookup fails.
- **File-store (user asked 5 Dec 2026):** `bot/utils/file_store.py` — `db['file_store']` keyed `slug|s<season>e<episode>|<quality>`. When an episode is uploaded to its set channel, `ChannelUploadMixin._upload_to_channel()` saves that message's `file_id` (+ channel/message id, size). `process_task()` checks the store BEFORE downloading: if the file is already in the destination channel, the episode counts as delivered without re-downloading or re-posting a duplicate; if the request is a DM/single request, the stored `file_id` is sent directly (no download, no upload). A dead `file_id` drops its entry and falls back to a normal download. The file itself lives on Telegram's servers in the channel message; the bot only stores the `file_id`. Only episodes uploaded AFTER this update get stored — older channel posts are not backfilled.

## Fixed — 5 Dec 2026 (RareAnimes batch 0/7: Toono fallback)

- **Diagnosis (log-confirmed):** `/batch` RareAnimes S10 Ep 19–25 found all 7 episodes but downloaded 0 in 43s. Log shows every episode hit `animetoonhindi.com/zipper/?url=...` then `Toono failed — trying RareAnimes fallback...` and moved on. Root cause: RareAnimes' WatchMultiQuality links are JS-player pages (animetoonhindi.com/zipper/ → streambeta → argon.razorshell.space JWPlayer) with no `data-url` / swift / codedew link, so `Resolver.get_hidden()` returns None. The old fallback chain then tried RareAnimes again and AnimeSalt from a Toono URL — both need a Toono URL, which a zipper task does not have, so both returned [] silently.
- **Fix:** new `_try_toono_fallback()` in `tasks.py` — when a RareAnimes task fails, try the same season/episode on Toono (whose Juicy player the bot already handles): slug from `task.series_slug` (set by `/batch` from the season-page URL) or from the series title, `Finder.get_info("https://toono.in/series/<slug>")`, match S/E, `get_hidden` → `get_swift` → `Downloader.download()`. `_try_fallback_chain()` now routes RareAnimes tasks to Toono first, then AnimeSalt. `process_batch()` copies `series_slug` to each episode task, and the 0-files fallback now also runs for `rareanimes` tasks.
- **Detection fix:** `detect_website()` now checks `animetoonhindi` → `rareanimes` BEFORE `toono` — "animeTOONhindi" contains "toono" as a substring and was mis-detected as Toono (hence the log's "Toono failed" for RareAnimes episodes).
- **Note:** a `rareanimes.app` DNS failure in the log (line 463) was from a bot process still running pre-fix code / an old lookup; the current code uses `.buzz`/`.foo`/`.mov`/`.com` only.

## Fixed — 5 Dec 2026 (RareAnimes domain moved, not down)

- **Correction: RareAnimes is NOT down — it moved domain.** The old `rareanimes.app` no longer serves the site (it redirects to `www.rareanimes.buzz`, season pages live on `rareanimes.foo`); the old `raretoonsindia.me` domain serves gambling spam. Verified live 5 Dec 2026: `rareanimes.buzz/naruto-shippuden/` lists Seasons 1–22, 500+ episodes, 1080p/720p/480p, and the Season 10 page (`rareanimes.foo/hindi/naruto-shippuden-season-10-...`) lists Episodes 01–25 with Hindi WatchMultiQuality links.
- `RAREANIMES_BASE` is now `https://www.rareanimes.buzz`, `config.py` patterns add `rareanimes.buzz` / `rareanimes.foo`, and the fallback in `tasks.py` uses the new base. Help texts now say `rareanimes.buzz`.
- **Cloudflare:** plain requests from a VPS datacenter IP get a 403 ("Your request was blocked") from the new domain, while a browser loads it fine. `RareAnimesFinder.get_soup()` now falls back to `curl_cffi` with a Chrome TLS fingerprint (same trick as AnimeSalt) when aiohttp returns nothing.
- **Batch range note:** RareAnimes lists episodes per season (Season 10 = Ep 01–25), NOT absolute numbers. For absolute Ep 215–221 use Season 10 Ep 19–25, e.g. `/batch https://www.rareanimes.foo/hindi/naruto-shippuden-season-10-episodes-hindi-dubbed-download-hd/ S10 Ep 19-25` (max 10 per batch).

## Fixed — 5 Dec 2026 (channel routing + caption, VPS)

- **AnimeSalt / monitor episodes went to DM instead of the channel:** the channel was looked up only from the downloaded filename, and finder titles like `Naruto Shippūden — Hindi Watch/Download` never slug-matched the name the channel was set with (`Naruto Shippuden`). `normalize_slug()` now folds diacritics (ū → u), `resolve_anime_channel()` strips suffixes (`hindi-watch-download`, `hindi-dubbed`, …) and falls back to the first two tokens, and `uploader.py` now tries `task.series_name` FIRST, then the filename. AnimeSalt direct-link tasks in `urls.py` also carry `anime_channel_id` / `channel_only` on the task itself, so the reply now shows whether it will go to the channel or DM.
- **Channel caption:** now the box format with real values (Season / Episode / Language / Quality / Size / Duration) plus `🔰 JOIN CHANNEL : @OHK_SHIT` — the old 3-line caption is gone. Size/duration come from the actual uploaded file.
- **Caption placeholders leaking raw:** a custom caption template could be posted with literal `{S} {E} {Q} {SZ} {D}` (uppercase placeholders survived the old lowercase-only fallback). All placeholder replacements are now case-insensitive, and any leftover `{..}` placeholder is replaced with `N/A` instead of being posted raw.
- **RareAnimes — still NOT usable (checked live 5 Dec 2026):** `rareanimes.app` returns no response (curl 000 / error 52) and `raretoonsindia.me` redirects to a gambling site (88IBET / pumabet307). No code change for it — the chain stays Toono → AnimeSalt.

Refactored from the original single-file layout into a split package.
Behaviour is preserved except for the fixes listed under "Fixed".

## What changed

### 1. FONT — `bot/utils/font.py`
Central helper `font(text)` renders text in Unicode small-caps
("Gearscript" style). Telegram has no custom fonts, so this is the
only way to get a distinct font look. Every handler sends text
through `font()`. It is idempotent and leaves backtick code, URLs
and /commands untouched.

### 2. COLOURED BUTTONS — `bot/utils/buttons.py`
One helper for every inline button, built on Kurigram's
`ButtonStyle` (`pyrogram.enums`):
- `primary_btn` — main actions, navigation, back, settings
- `success_btn` — confirm / done
- `danger_btn` — delete / cancel / close
- `default_btn` — everything else
- `kb(rows)` — builds the markup

**Kurigram is required** — Pyrogram has no `ButtonStyle`.
`requirements.txt` now says `kurigram>=2.2.27` instead of
`pyrogram`. Imports stay `from pyrogram import ...` because
Kurigram ships the same `pyrogram` package name.

### 3. SPLIT — new layout (no file over 500 lines)
```
main.py
bot/
  config.py  database.py  bot_instance.py
  handlers/
    __init__.py
    users/     start, urls, monitor, batch, manage, customize,
               channels, rename, input, cancel, leech
    admin/     moderation, premium, broadcast, maintenance,
               restore, admins
    callbacks/ misc
  services/
    scrapers/  http, chrome, cookies, finders, toono, resolvers,
               hybrid, downloaders, direct, aria_downloader
    workers/   uploader, channel_upload, tasks, batch, runner,
               monitor, maintenance
    selenium_fallback.py
  utils/
    font, buttons, formatting, media, files, captions,
    access, system, status, help_text
```
All imports are absolute (`from bot.config import ...`).
No circular imports.

### 4. LIGHTWEIGHT
Selenium/Chrome is no longer used for normal scraping — everything
goes through aiohttp + BeautifulSoup (`bot/services/scrapers/`).
Selenium remains only for the Codedew JS-redirect chain
(`bot/services/selenium_fallback.py`), which genuinely needs a
real browser. `webdriver-manager` is removed; the fallback uses
the system chromedriver (the Dockerfile already installs it).

## Fixed during assembly (pre-existing bugs in the original)

1. **`send_backup_to_channel` did not exist.** `handlers.py` and
   `workers.py` both imported and called it, so the original bot
   failed on import. It is now defined in `bot/utils/system.py`
   (sends the backup zips to `BACKUP_CHANNEL` with a stats caption).
2. **Semaphores were `None`.** `main.py` created the download /
   upload / batch semaphores and `queue_lock` AFTER `workers.py`
   had already imported them as `None`, so `async with queue_lock`
   would crash the worker loop. They are now created in
   `bot/database.py` at import time.
3. **Missing imports that crashed at runtime** (`urllib`, `base64`,
   `ARIA2C_BIN`, `PROGRESS_UPDATE_INTERVAL`, `clean_unwanted_tags`,
   `progress_bar`, `fmt_time`, `safe_request`, `BeautifulSoup`,
   `clean_page_title`, `role`, `HELP_USER/ADMIN/OWNER`, `fuzzy`,
   `auto_correct_tags`, `requests`, `Downloader`, `delayed_cleanup`,
   `is_zip_file`, `ensure_mp4_extension`, `split_video`,
   `TOTAL_WORKERS`, `MIN_INTERVAL`, `MAX_INTERVAL`, `DB_FILE`,
   `pickle`).
4. **`Status` import paths** — `Status` moved from scrapers to
   `bot/utils/status.py`; four handler files were fixed to import
   it from there.
5. **`RareAnimesFinder.resolve_codedew`** was sync but called async
   `get_soup()` without `await` — made async.
6. **`is_master()` was called but never defined** — defined in
   `bot/handlers/callbacks/misc.py` as "nobody is master", matching
   the original effective behaviour (no master role exists).
7. **`BASE_DIR`** now points at the project root (it pointed at
   `bot/` after the move, which would have moved `downloads/`,
   `database/`, etc. under `bot/`).
8. **`main.py` name shadowing (found by the live test, 3 Dec 2026).**
   `from bot.bot_instance import bot` was overwritten by the later
   `import bot.handlers`, so `bot` became the package and
   `bot.start()` crashed with `AttributeError`. The client is now
   imported as `client` (`client.start()` / `client.stop()`).
9. **`detect_website` return type (found by the live test, 3 Dec 2026).**
   It returned only the key string, but all five call sites
   (`handle_url`, `/batch`, `/set`, `/l0`, `process_task`) unpacked
   it as `(site_key, site_data)`, so every URL crashed with
   "too many values to unpack". It now returns the tuple, with
   'raretoonsindia' / 'animedub' normalised to the
   SUPPORTED_WEBSITES keys 'rareanimes' / 'animedubhindi', and
   `(None, None)` for unknown URLs.
10. **Selenium fallback for JS-only download pages (added 3 Dec 2026).**
    The Toono CDN chain (`toonotron.php` auto-submit form ->
    `liptron.php` -> argon player page) only reveals download links
    after JavaScript runs a signed API call (`/api/videos/.../links`,
    403 "Invalid signature" over plain HTTP). `Downloader.download()`
    now tries `selenium_get_quality_links()` (new in
    `bot/services/selenium_fallback.py`) once per task when the HTTP
    scan finds 0 links: headless Chrome follows the whole chain and
    harvests the rendered `.download-options a` buttons plus the
    browser cookies (saved for aria2). The import is lazy inside
    `download()` to avoid a circular import. `chrome.py` also gained
    `CHROME_PROXY` (explicit `--proxy-server`) and
    `CHROME_IGNORE_CERT_ERRORS=1` support for VMs whose egress proxy
    MITMs TLS — both unset on Render, so deploy behaviour is
    unchanged. `get_chrome_options()` also uses page-load strategy
    "eager" so `driver.get()` returns at DOMContentLoaded instead of
    waiting for every subresource (challenge iframes can hold the
    load event open). This is the one place Selenium is genuinely needed,
    per the original lightweight rule. Superseded as the FIRST
    fallback by item 11 (Juicy API flow) — Selenium now only runs
    if the Juicy flow also finds nothing.

11. **JuicyData API flow — pure-HTTP fix for the Toono/argon CDN
    (added 3 Dec 2026, replaces Selenium as the first fallback).**
    The argon player page's `application.js` was deobfuscated (string
    table decoded via node) to recover the exact signed-API contract:
    `POST routes.ping {"_token", "__type": "dawn", "pingID": <32-hex
    visitorId>}` (fire-and-forget, 204) then `POST routes.links
    {"captcha": null, "_token": token}` -> `{"success": true,
    "qualities": [{"label": "720P HD", "link": ...}]}`. The routes
    are signed and bound to the client IP that fetched the player
    page, so the player GET + ping + links MUST share one TCP
    connection (one egress IP): aiohttp does NOT reliably reuse the
    connection through a proxy (each request got a fresh CONNECT
    tunnel and a fresh egress IP -> 403 "Invalid signature" even
    with the correct body/headers, and the same for a random
    visitorId), so the argon part runs over a single pre-connected
    socket via `http.client` in a thread (`bot/services/scrapers/
    juicy.py`, `_open_tunnel` honours `HTTPS_PROXY`/`HTTP_PROXY`
    for the CONNECT, direct-connects otherwise). The visitorId is
    a FingerprintJS hash; the server only requires a ping to have
    happened — a random 32-hex value is accepted (verified live).
    `juicy_get_quality_links(start_url)` follows the whole chain
    over aiohttp (episode data-url hidden link -> toonotron landing
    form -> liptron iframe) and then runs the single-connection
    flow. `Downloader.download()` tries it once per task when the
    HTTP scan finds 0 links, BEFORE the Selenium fallback (which
    stays as the last resort for other JS CDNs); the player URL is
    used as the aria2 referer for Juicy links. Verified live in
    the dev VM: Naruto S1E1 returns 360p + 720p direct links
    (groovy.monster). Note: the dev VM's egress proxy rotates IP
    per connection, which is exactly why the single-connection
    trick is required there; on Render (stable IP) the same code
    works, and plain aiohttp would likely work too — but the
    single-connection path is kept as it is correct everywhere.

## Live test (3 Dec 2026)

The bot starts and passes all checks, but could NOT connect to
Telegram from the dev VM: the sandbox egress blocks direct TCP
(MTProto) — `other_tcp` is set to Deny in Muse settings. Fix: Muse
settings → Permissions → Direct network protocols → switch
`other_tcp` from Deny to Ask, then run the bot. On Render/Railway
this block does not exist.

## 12. Cleanup pass — comments removed, rebrand, channels removed, short messages (3 Dec 2026, user request)

- All `#` comments and all docstrings removed from every `.py` file (60 files, ~1,045 removed). The first stripping pass used `tokenize.untokenize`, which left 444 stray backslash-only lines where multi-line docstrings had been; those were deleted and the tree re-verified (0 left, all files compile). No logic changed — verified by compile + import test after the cleanup.
- Rebrand: every "Developed by RJ" → "Developed by Lula Coder" (start.py, callbacks/misc.py). All `@Wejdufjcjcjc_bot` and `t.me/auto_uploading` references removed from messages.
- Channels removed (for now): `bot/handlers/users/channels.py` deleted (the /addchannel, /seechannel, /delchannel commands are gone); force-subscribe removed (`check_force_sub` now always returns joined); channel upload disabled (`ChannelUploadMixin._upload_to_channel` is now a no-op and the uploader's linked-channel list is empty); `BACKUP_CHANNEL` set to `None` in config.py, so backups are saved locally in `backups/` instead of being sent to a channel (`send_backup_to_channel` and `cleanup_old_backups` return early when no channel is set; /backup and the scheduled backup report "saved locally"). The /dashboard no longer shows a Channels count. Note: the uploader still carries the (now inert) channel progress-display fields and `db['channels']` cleanup in manage.py — they never trigger because no channel can be linked.
- Messages shortened: /start (both premium and non-premium) and the help-panel back message are now 2–4 short lines plus the main /commands; the premium-required message is short and says "Contact the owner"; HELP_USER no longer has a CHANNEL LINKS section and the "Full Guide" channel button is gone. All work is via /commands (/set, /batch, /list, /del, /l0, /thum, /setcaption, /status, /cancel, …).
- This zip INCLUDES a real `refactored/.env` (API_ID, API_HASH, BOT_TOKEN, OWNER_ID) at the user's explicit request — they will revoke the bot token once the bot runs well. Do NOT share this zip. The `.env.example` template is still present.

## 13. Download fix — stale User-Agent was the blocker, not the IP (4 Dec 2026, 00:33–01:30 IST)

Root cause found: the groovy.monster file server rejects the OLD Chrome/120 User-Agent that `BROWSER_UA` (`bot/services/scrapers/http.py`) had been sending. The user was right — it was NOT an IP problem. Proof, same fresh link, same VM, same minute: curl_cffi with a Chrome/158 UA returned **200 + the real 46.6 MB video**, while the identical request with the Chrome/120 UA returned **403 + the 2,431-byte error page**. Every earlier failure (aria2 code 22, curl, Python urllib, aiohttp) used the Chrome/120 UA.

What was tested (fresh Juicy 360p link for Naruto S1E1, verified each time):
- **Browser (Selenium + Chrome 158): VERIFIED.** Opened the argon player page, clicked "360P SD 44.49 MB • MP4", downloaded `[RAI] Naruto Shippuden S01E01 in Hindi_360P SD.mp4`, **46,651,824 bytes**, ffprobe: h264 640x360 + aac, 23 min 13 s — a real episode, not the 403 page. This worked in the VM despite its rotating egress IP. (720p browser attempt timed out once: the button text was still empty when clicked — button matching has since been made to wait for populated text; see below.)
- **curl_cffi (Chrome TLS/JA3 impersonation): VERIFIED.** Standalone test: HTTP 200, Content-Length 46,651,824, real video bytes. The bot's own `Downloader.download_with_curl_cffi` (new method): full 46.6 MB file, ffprobe-clean. Requires the `curl_cffi` package (added to `requirements.txt` as `curl_cffi>=0.8`).
- **aria2: VERIFIED (with the new UA).** Same command that 403'd before now downloads the full 46.6 MB file (OK, ~2.3 MiB/s) once the UA is Chrome/158. No aria2 change was needed — only the UA.
- **yt-dlp: FAILED, HTTP 403.** It uses a non-browser TLS stack for generic URLs, so the server rejects it. Not used.
- **aiohttp (`download_with_http`): inconclusive in this VM** — connection timeout (VM egress proxy slowness), not a 403. It now uses the fixed UA, so it should behave like the other methods; kept as a fallback.
- **VM IP-rotation caveat:** this VM's egress proxy rotates its public IP per connection, so a 403 here alone never proved a method broken. But the UA fix was verified *in this VM* (aria2, curl_cffi and the browser all returned 200/full files despite the rotation), which shows the IP is not the blocker — the stale UA was.

Changes:
- `bot/services/scrapers/http.py`: `BROWSER_UA` updated from Chrome/120 to **Chrome/158** (`Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36`). This single change fixes aria2, aiohttp and curl_cffi, since they all send this UA. (`juicy.py` already used a Chrome/158 UA, which is why link-fetching always worked.)
- `requirements.txt`: added `curl_cffi>=0.8`.
- `bot/services/scrapers/aria_downloader.py`: new `download_with_curl_cffi` (+ `_curl_cffi_sync`, run via `asyncio.to_thread`, Chrome impersonation, browser headers, streamed to file, cancels cleanly) and new `_is_juicy_link` helper (groovy.monster link or argon/razorshell referer). Fallback order for Juicy links is now **curl_cffi → aria2 → aiohttp → Brave browser**; non-Juicy links keep **aria2 → aiohttp → browser**. (An earlier pass tried the browser first for Juicy links; it was reordered after aria2 was verified working with the new UA, because the browser is the slowest method.)
- `bot/services/scrapers/browser_download.py`: button matching now waits (up to ~30 s) for the download buttons' text to be populated by JS before clicking, and no longer falls back to clicking the first button blindly when the wanted quality is not found.
- `bot/services/scrapers/chrome.py`: already detects Brave (from the previous step); unchanged here.

Laptop setup (Fedora): run `pip install -r requirements.txt` in the venv (installs `curl_cffi`). For the browser fallback only: `sudo dnf install chromedriver` (its major version must match Brave's; otherwise download the matching chromedriver and set `CHROMEDRIVER_PATH`). No `.env` change is needed. The bot was NOT run live and no Telegram message was sent during this work; the user must run `/batch` on their laptop to confirm end-to-end.

## 14. Chromedriver fix + command menu + shorter messages + quotes (4 Dec 2026, ~01:50 IST)

**Chromedriver — root cause:** the VM restart wiped Chrome and chromedriver (`/usr/local/bin/chromedriver` and `/usr/bin/chromedriver` both gone), so the Selenium quality-links fallback failed for every episode (Ep 1, 2, 3: "No system chromedriver found") and only 360p+720p were found. The user asked to fix it after the /batch upload finished (it did — all 3 episodes, 360p+720p each).
- `bot/services/scrapers/chrome.py`: `_chrome_service()` now also checks `/usr/local/bin/chromedriver` and `~/.local/bin/chromedriver` (in addition to `CHROMEDRIVER_PATH`, `shutil.which("chromedriver")`, `/usr/bin/chromedriver`, `/usr/lib/chromium/chromedriver`, `/usr/lib/chromium-browser/chromedriver`).
- VM: installed Google Chrome **158.0.8127.107** and the matching ChromeDriver **158.0.8127.107** (Chrome for Testing zips) under `~/chrome/` (`chrome-linux64/`, `chromedriver-linux64/`), with symlinks in `~/.local/bin/` (persists across VM restarts) and `/usr/local/bin/` (this VM session). Detection verified: `_chrome_service()` finds `/usr/local/bin/chromedriver` and Selenium launches Chrome 158 and loads a page (needs the VM egress proxy — `chrome.py` now falls back to `https_proxy`/`http_proxy` when `CHROME_PROXY` is unset). Note: the VM restart wipes `/usr/local/bin` and `/usr/bin`, so after a restart only the `~/chrome/` copy and `~/.local/bin` symlinks survive; re-create the `/usr/local/bin` symlinks if needed.
- Laptop setup (Fedora): `sudo dnf install chromedriver` puts it in `/usr/bin/chromedriver`, which the code already checks — no change needed there. If Brave's major version differs from the dnf chromedriver, download the matching driver and set `CHROMEDRIVER_PATH`.

**Command menu:** `main.py` now calls `await client.set_bot_commands([...])` after `get_me()` (Pyrogram `types.BotCommand`), wrapped in try/except so a menu failure never crashes startup. Menu: start, batch, set, list, website, status, cancel, l0, thum, setcaption, help. Also added a real `/help` command handler (`start.py`): the /start text had advertised `/help` but no handler existed — it now replies with the HELP_USER panel (HELP_ADMIN for admins). Restart-notify to the admin is unchanged.

**Shorter messages:** removed the `━━━━` divider filler and redundant section headers from the user-facing replies: /start, /batch (usage / unsupported / invalid range / not-found / queued), /set, /list, /website, /status, /cleanup (confirm + done), /cancel (task list + confirmations), /l0 (usage / starting / progress / extract / upload / done), /thum list, caption save/view/delete, URL detect/queue messages, worker progress (detect / resolving / batch progress / summary / upload / complete), new-episode notice, premium-required, premium expiring/expired/cleanup notices. Essential info kept (title, season, episode, counts, file sizes). Log `print()` lines untouched. The CAPTION_GUIDE reference kept all its tags/variables, dividers removed. HELP_USER/HELP_ADMIN/HELP_OWNER panels kept as the command reference (one line per command).

**Quotes:** `bot/utils/font.py` now protects HTML tags (`<[^>]+>`) and `<code>...</code>` spans in addition to backtick code, URLs and /commands — verified: `<blockquote>`, `<b>`, `<u>`, `<code>` survive `font()` intact, and video captions (`caption=font(cap)`) no longer get their HTML tags mangled into small-caps. Messages that carry an important note/warning now use `parse_mode="HTML"` with `<blockquote>` (batch max-episodes note, leech split note, cleanup irreversible warning, premium-required note, premium expiring/expired deletion warnings) and `<u>`/`<b>` for headings. Only applied where it genuinely helps; the rest stays Markdown.

## 15. Channel upload — general single upload channel + Naruto S10E197–E380 job (4 Dec 2026, ~04:00 IST)

**Channel (general, not Naruto-only):** the bot now has ONE configured upload channel, `-1004370655255` (@Naruto_Shippuden_hindiDubbe, verified via Bot API getChat; bot is admin). When `CHANNEL_ID` is set, episode uploads (monitor or batch, any series) go to that channel and the DM send is skipped — the channel is the normal destination. No multi-channel manager; one channel for now. The Naruto S10E197–E380 job is the first use of it.
- `bot/config.py`: `CHANNEL_ID=-1004370655255`, `CHANNEL_SERIES_URL=https://toono.app/series/naruto-shippuden`, `CHANNEL_THUMB=thumbnails/naruto_channel_thumb.jpg`, `CHANNEL_BATCH_START_EP=197`, `CHANNEL_BATCH_END_EP=380`, `CHANNEL_BATCH_PROGRESS_FILE=channel_batch_progress.json`.
- `bot/services/workers/channel_upload.py`: `_upload_to_channel` is now real (was a stub returning immediately). It sends the video with `send_video` to the channel, `file_name` per the format below, clear caption, custom thumbnail, `supports_streaming=True`, FloodWait retries (3 attempts). It uploads only ONE file per episode — the preferred quality (see below) — and skips the rest (returns None = deliberate skip, not a failure). Returns True on success, False on a real send failure.
- `bot/services/workers/uploader.py`: `user_channels` is the configured channel for every upload (no per-series matching, no Naruto-only gate). `channel_only` is True whenever `CHANNEL_ID` is set, so the DM send is skipped generally. `channel_uploaded` is set on the episode task only when the channel send succeeds. `_get_file_details` falls back to `task.season` for the season (batch 3-tuples carry it). The channel `thumb` is passed through; the Naruto thumbnail is used when the series is Naruto Shippuden, otherwise the normal (user/auto) thumbnail.
- `bot/services/workers/batch.py`: handles 3-tuples `(season, episode, url)` and sets `ep_task.season`; propagates `is_channel_batch`/`channel_only` to each episode task. Since a channel is configured, an episode counts as success ONLY if `channel_uploaded` is True (a download without a channel send is a failure). On success it records progress. After the batch, if the highest successful episode is ≥ 380, it posts a completion note, saves the DB and exits the process (`os._exit(0)`) — the bot stops. (The stop-after-380 is specific to the Naruto job, gated on `is_channel_batch`.)
- `bot/services/workers/channel_batch.py` (new): `seed_channel_batch()` runs on startup (background task in `main.py`). It reads the progress file (default last done = 196, since the user already uploaded up to S09E196), fetches the Toono series page via `Finder.get_info`, filters episodes 197–380 (keeping each episode's own season), and queues ONE batch task via `add_to_queue` (bypasses the /batch handler's `MAX_BATCH=5` limit — `add_to_queue` itself only enforces `MAX_QUEUE`). Progress is persisted to `channel_batch_progress.json` (`{"last_done": N}`) after every successful episode, so a restart (VM replacement, timeout) resumes from the next episode instead of re-uploading. If the file already says ≥ 380, it does not seed.
- **Filename (exact pattern, actual quality):** `@ohk_shit <Series>[S<season>E<episode>][<quality>] [<language>].mp4` — e.g. `@ohk_shit Naruto Shippuden[S10E197][720p] [Hindi].mp4`, `@ohk_shit Naruto Shippuden[S18E380][720p] [Hindi].mp4`. Season zero-padded to 2 digits, episode to 3. Built in `channel_upload.channel_filename`.
- **Caption (short, clear):** title + `Season <n> • Episode <n>` + `<quality> • <language> Dubbed`, via the font helper. Built in `channel_upload.channel_caption`.
- **Thumbnail:** the user's "ANIME SHIT" Naruto screenshot (`IMG_20261204_014806_348.jpg`, 826×469) resized to 640×360 JPEG (`thumbnails/naruto_channel_thumb.jpg`, 27 KB) and used for Naruto Shippuden channel sends; other series use the normal thumbnail.
- **480p note (important):** the source does NOT offer 480p for these episodes. Juicy returns `['360p', '720p', '1080p']` for S10E197 and the Selenium quality-links scan found nothing more ("no download buttons appeared in time"); the downloader itself logs `Missing: {'480p'}`. So there is no 480p file to upload, and a 480p-only filter fails every episode (verified: Ep 197 failed on the first run for exactly this reason). The channel therefore takes the **preferred available quality, 480p > 720p > 1080p > 360p** — for these episodes that is **720p** — and the filename/caption use the ACTUAL quality (`[720p]`), not a mislabelled `[480p]`. If the user wants a literal 480p file, the 720p would have to be transcoded with ffmpeg (slow, lossy); that is NOT done. The `[480p]` in the user's format is honoured whenever 480p is actually available.
- **S/E bug found and fixed during the first run:** the downloaded file is named `Naruto Shippuden S10E01 (197) in Hindi_720P HD.mp4` — `S10E01` is the within-season number, so the channel filename first came out as `[S10E001]` instead of `[S10E197]`. `Uploader._get_file_details` now prefers the task's absolute season/episode (the batch carries them) over the filename parse. The wrong upload was stopped before it completed, so no wrongly-named file reached the channel; Ep 197 re-uploaded as `[S10E197]` and the progress file confirms it.
- **Run:** the bot runs with a 5-hour timeout (`timeout 18000`); the user will deploy to Railway afterwards and the progress file lets it resume there. At the observed pace (a few minutes per episode for download + upload) 184 episodes will NOT finish in 5 hours; the user already approved a 2-hour extension if needed, and the progress file covers longer gaps.

## 16. Channel upload stuck-session fix + animesalt.cx investigated, NOT added (4 Dec 2026, ~07:30 IST)

**Ep 228 upload failure — root cause:** Ep 228 (S11E228, 720p) channel upload failed 28 times with `TimeoutError: Waited 15s to invoke "upload.SaveBigFilePart", and Session(dc_id=1, is_media=True, state=STARTING) is not started`. Cause, verified in the vendored Kurigram source (`pyrogram/session/session.py`, `client.py`): `save_file` gets the media session via `get_session(dc_id, is_media=True)`, which returns the EXISTING session from `client.media_sessions` without checking its state. That session's TCP/proxy connect had hung, leaving it stuck in STARTING — and `Session.start()` early-returns when the state is STARTING, so it can never recover on its own. Every `send_video` then waits 15s (`WAIT_TIMEOUT`) for `is_started` and raises the same TimeoutError. The old 3-attempt retry just re-invoked the same stuck session, so it could never succeed. (Ep 226–227 had uploaded fine; the session went bad between 227 and 228, after the earlier Telegram + Toono connection drops.)
- Fix in `bot/services/workers/channel_upload.py`: `_is_stuck_media_session_error(e)` detects this exact TimeoutError (`"is not started"` + `"SaveBigFilePart"`); `_reset_stuck_media_sessions()` stops every media session stuck in STARTING and removes it from `client.media_sessions`, so the next `send_video` builds a brand-new session with a fresh connection (a healthy STARTED session is never touched). The retry loop (now 4 attempts) calls the reset + waits 10s on this error, 3s on other errors. Verified by a mock test (stuck session discarded, healthy session kept, predicate correct) and live: Ep 228's already-downloaded 720p file was uploaded to the channel after the restart.
- **animesalt.cx — investigated, NOT added as a source.** The site is reachable (homepage + series page HTTP 200), has Naruto Shippuden in Hindi, and its episode download table lists 480p / 720p / 1080p (Multi-Audio, Mega) — so a real 480p file exists there in principle. BUT all three download links (`?trdownload=1/2/3&t=ser&trid=...`) redirect to the MEGA file host (Ep 228: 480p 195.48 MB, 720p 229.94 MB, 1080p 292.96 MB), and **that file host is blocked in this VM** — the sandbox refuses any access to it, even DNS. The only other video source is the abyssplayer streaming player (1080p only, JS-loaded, no direct link in the static HTML). So no file can be downloaded from animesalt.cx here, and no code was added for it — adding a source with no working download path would be fake. The Toono "no data-url" failures (Ep 208–225) remain a Toono-side problem; the fallback was not implemented. If the file host ever becomes reachable (e.g. on the user's laptop or Railway), the mapping is: series page `https://animesalt.cx/series/naruto-shippuden/`, episode `https://animesalt.cx/episode/naruto-shippuden-<SxE>/`, download table rows `trdownload=1` (480p) / `2` (720p) / `3` (1080p) → file-host links.
- **UPDATE 4 Dec 2026, ~09:15 IST — AnimeSalt fallback NOW ADDED (user asked 08:38 IST: fix animesalt properly, 360/720/1080 as available).** New `bot/services/scrapers/animesalt.py` (curl_cffi fetch — aiohttp times out on animesalt.cx here; episode download table parsed for 480p/720p/1080p/360p; `?trdownload=` links followed to MEGA; `mega.py` + `tenacity>=8.2` added to requirements.txt; every MEGA step threaded with timeout, fails gracefully). Wired in `bot/services/workers/tasks.py` (`_try_animesalt_fallback`, called when Toono fails for an episode) and exported from `bot/services/scrapers/__init__.py`; `downloaders.py` now logs unavailable qualities as skipped (`"Unavailable this episode (skipped)"`) instead of failing the episode. Status: code imports cleanly (live bot running it since 09:16 IST); Toono worked for Ep 208–209 so the fallback hasn't triggered live yet, and the MEGA download path is still UNVERIFIED in this VM (MEGA blocked here) — it is implemented for the user's PC / Railway. The PC zip from 03:06 UTC does NOT contain this fix — the 6 changed files must be sent separately.
- **UPDATE 4 Dec 2026, ~10:25 IST — fallback gap fixed (Ep 215).** Ep 215 FAILED on Toono in the gap-fill run: hidden link extracted fine, but the Juicy player read timed out, Selenium found no download buttons, and after 3 scan attempts the download returned 0 files — and AnimeSalt never triggered. Root cause: `_try_animesalt_fallback` was only called when `get_hidden` returned nothing or `get_swift` returned nothing; it was NOT called when `dl.download(swift)` returned 0 files. Fix in `bot/services/workers/tasks.py` (third call site, Toono only): after `dl.download(swift)` returns 0 files and `site_key == "toono"`, call `_try_animesalt_fallback(task, st)` and use its files if any. Verified live that the resolver finds all three MEGA links for Ep 215 (480p/720p/1080p); the MEGA download itself is still unverifiable in this VM (blocked). Files-only fix — the running gap-fill bot (old code in memory) was NOT restarted, so Ep 215 stays failed in this VM run; the fix applies to the PC copy and any future run. Only `tasks.py` changed for this fix.

## 17. Gap-fill 208–225 run + quality handling + 720p preference (4 Dec 2026, ~08:34–10:45 IST)

**User's question ("thik hoga ya nahi"):** Toono WAS fixed for 208–225 — verified live with the bot's own code before the run: Ep 208, 210, 215 all resolved (hidden link → swift → Juicy 360p/720p/1080p on groovy.monster). The original "No data-url" failure was gone (Toono-side, transient). 480p still does not exist on Toono — user accepted 720p.
**Gap-fill run (targeted batch, timeout 7200 from ~09:16 IST):** Ep **208–214 ✅ uploaded to the channel (720p, 3 files each)**; Ep **215–225 ❌ ALL FAILED (11 consecutive)** — NOT the old data-url error: hidden link extracted fine, but the Juicy player endpoint (`argon.razorshell.space`) started returning **502 / read timeouts** from Ep 216 onward, Selenium found no buttons, 3 scan attempts, 0 files each. A Juicy/Toono-side outage, not episode-specific. AnimeSalt never triggered for any of them (running bot has the pre-fix code; the 0-files-path gap fix came after the run started). **Progress `last_done` 214.** The batch finished all 18 (7 done, 11 failed); the bot did NOT exit (max done 214 < END 225) and is idle. **Main batch restore point is 239** (progress when the main bot was stopped for the gap-fill; backup at `/tmp/channel_progress_backup_239.json`). **Main batch resume (240–380) DEFERRED: Juicy still down at ~10:51 IST** — live test of Ep 240: hidden OK, swift OK, Juicy player GET 502, no links. Restarting into the outage would fail 240+ the same way and create new gaps (a failed episode is skipped once a later one succeeds). Retry 215–225 when Juicy recovers, or via AnimeSalt on the PC (MEGA works there). **Final state 10:51 IST: gap-fill bot stopped (idle, batch finished); progress RESTORED to 239** (main-batch position; backup `/tmp/channel_progress_backup_239.json`); main bot NOT restarted — restart it (fresh 5h timeout, normal env, no START/END overrides) only after Juicy recovers, and reset the log-watch state file to 0 first (fresh log).
**Quality handling (user: "360, 720, 1080 should come; whatever is available is fine"):** `bot/services/scrapers/aria_downloader.py` `download()` now only expects qualities the source actually offered (`offered_qualities` from scan/Juicy/Selenium) instead of the hardcoded `{"360p","480p","720p","1080p"}` — 480p is never expected/retried/warned on Toono. Missing an offered quality logs ONE info line per episode (`"Unavailable this episode (skipped)"`); the episode still succeeds with what downloaded. Verified live in the gap-fill run: **0 "Missing:" warnings** across 7 successful episodes (previously 1 per episode). `bot/services/scrapers/downloaders.py` (GDFlix path) softened the same way. **Channel preference:** `bot/services/workers/channel_upload.py` `QUALITY_PREFERENCE` changed from `["480p","720p","1080p","360p"]` to **`["720p","1080p","480p","360p"]`** (720p preferred per user's decision); filename/caption default quality changed from 480p to 720p.
**AnimeSalt fallback (see item 16 for the full implementation):** new `bot/services/scrapers/animesalt.py` (curl_cffi fetch — aiohttp times out on animesalt.cx here; table parsed for 480p/720p/1080p; trdownload → MEGA links; mega.py download, threaded with timeout); wired in `tasks.py` as `_try_animesalt_fallback` (3 call sites: no hidden link, no player URL, download returns 0 files). Live-verified the resolver returns real MEGA links for Ep 208 and Ep 215; the MEGA download itself is UNVERIFIED in this VM (MEGA blocked — the download call hangs/retries, never completes). Implemented for the user's PC / Railway. Files changed for the PC copy: `bot/services/scrapers/animesalt.py` (new), `bot/services/scrapers/__init__.py`, `bot/services/scrapers/downloaders.py`, `bot/services/scrapers/aria_downloader.py`, `bot/services/workers/tasks.py`, `bot/services/workers/channel_upload.py`, `requirements.txt` (+mega.py, tenacity>=8.2). No zip. Do NOT run the VM bot and the PC bot at the same time (same token/session).

## 18. Interactive per-anime commands: /anime, /set_channel, /set_thumb, /set_monitor, /set_rename (4 Dec 2026, evening)

**User's spec (4 Dec 2026):** the bot must be driven by Telegram commands, in the user's own flow: `/anime <name>` (fuzzy search even with wrong spelling) → pick season → pick episode/range → download with Toono → RareAnimes → AnimeSalt fallback (owner gets a DM when Toono errors); `/set_channel <id> <name>`; `/set_thumb <name>` (send image); `/set_monitor <name>` (watch all 3 sites, new episodes to the set channel); `/set_rename <name>` (template with `{season} {episode} {quality} {audio}`). Wording fixed in Gearscript, an image on every screen.

**New files:**
- `bot/handlers/users/anime.py` — all 5 commands + pick/back/home/help/close callbacks + text waiting states (season, episode range, rename template) + photo waiting state (thumb). Every screen is a photo message (rotating anime pool) with a BOLD Gearscript heading + `<blockquote>` body + buttons (Back DEFAULT, Home PRIMARY, Help PRIMARY, Close DANGER — Close deletes the message). Multi-step commands are DM-only (short notice in groups). `/anime` auto-picks a single clear winner (score ≥ 0.85), otherwise shows match buttons (max 8).
- `bot/services/anime_search.py` — fuzzy search. Toono's search page (`https://toono.app/?s=<query>`) lists /series/ links even for a misspelled query; candidates are ranked by difflib similarity. AnimeSalt has no working search, so it is only tried by exact slug guess. A wrong slug is a 404 on both sites, so slug guesses are verified by fetching the series page. Verified live: "black clovr" → Black Clover 0.96; "mob psycho" → Mob Psycho 100 (Toono + AnimeSalt, slug `mob-psycho`).
- `bot/utils/anime_settings.py` — per-anime settings keyed by normalized slug in the existing db dicts (slug keys are strings, old per-user keys are ints, so no collision): `db['channels'][slug] = {'id','name','set_by'}`, `db['thumbnails'][slug] = {'file_id','path','name'}`, `db['rename_rules'][slug] = template string`. `apply_rename_template()` renders `{season} {episode} {quality} {audio}`. Per-anime settings OVERRIDE the global defaults.
- `bot/utils/photos.py` — rotating anime photo pool (same approach as the unzip bot): real 1920x1080 wallpapers in `assets/start_photos/` (9 files copied from the unzip bot, 3.4 MB), random pick with no immediate repeat per chat; waifu.pics API fallback; plain text if no photo. `assets/start_photos/` is new.
- `test_animesalt.py` (already delivered) is the standalone AnimeSalt end-to-end test; MEGA download was VERIFIED on the user's PC 22:30 IST (Ep 215, 720p, 227.7 MB).

**Fallback chain (`bot/services/workers/tasks.py`):** new `_try_fallback_chain(task, st, reason)` at the same 3 call sites as the old AnimeSalt fallback (no hidden link, no player URL, 0 files downloaded). Chain: Toono → RareAnimes (`_try_rareanimes_fallback`: resolves the episode on rareanimes.app via RareAnimesFinder and downloads the multiquality link) → AnimeSalt. `_notify_owner_toono_error` sends a short DM to `db['owner_id']` when Toono fails — ONLY for tasks flagged `anime_flow` (the /anime flow); the channel batch and other flows are unaffected. **RareAnimes is currently UNRESOLVABLE (verified live 4 Dec 2026): rareanimes.app closes the connection; raretoonsindia.me now serves gambling spam (88IBET). The step is attempted honestly and returns [] — it is never faked.** Verified in the smoke test: `_try_rareanimes_fallback` returns [] gracefully.

**Per-anime hooks (channel/thumb/rename):**
- `bot/services/workers/uploader.py` — `upload_to_user` resolves the anime's channel from `db['channels']` (slug from the display name); if set, uploads go to that channel and the DM is skipped (channel-only). No global channel any more. Per-anime thumbnail (`thumbnails/anime_<slug>.jpg`) wins over per-user thumbs and is passed as a local file to the channel upload. Per-anime rename template renders the DM filename.
- `bot/services/workers/channel_upload.py` — `channel_filename(..., rename_template=None)` renders the per-anime rename template for the channel filename (default `@ohk_shit {series}[S..E..][q] [lang].mp4` when no template). Thumbnail is the passed-in per-anime thumb. `chat_id` comes only from `channel_info` (no global fallback; returns False when no channel is set).
- `bot/services/workers/batch.py` — `process_batch` propagates `anime_flow` and `channel_only` to episode tasks; `needs_channel` is now per-anime (channel set for the series), not the global CHANNEL_ID.
- `bot/services/workers/monitor.py` — new `site_key == 'multi'` branch: `_check_multi_sources()` checks Toono, AnimeSalt and RareAnimes for new episodes of a name-monitored anime (deduplicated by (season, episode), Toono preferred), queues download tasks with the source URL/season/site, and sets `channel_only` when the anime has a channel. Monitor entries are keyed `multi_<slug>` with a `sources` dict of the 3 series URLs.
- `main.py` — command list now has 16 commands (5 new added, all descriptions in Gearscript via `font()`).
- `bot/handlers/__init__.py` — imports the new `anime` module. `bot/handlers/users/input.py` — new commands added to both text-handler exclusion lists. `bot/utils/help_text.py` — HELP_USER lists the 5 new commands.

**Verification (VM venv, Python 3.12):** `py_compile` clean on all 14 new/changed files. Import test: `bot.handlers` + `main` import cleanly; dispatcher has 58 handlers (49 message + 9 callback) and 44 commands registered — the 39 pre-existing commands (including `thum`, registered as an AndFilter) plus the 5 new ones; no existing command removed or renamed. Smoke test (`/tmp/anime_smoke_test.py`, live): misspelled "black clovr" → Black Clover 0.96; "mob psycho" → Mob Psycho 100; user's rename template renders exactly `[@ohk_shit] Smoking Behind The Supermarket with You [S1E3] [720p] [Hindi].mp4`; RareAnimes fallback returns [] gracefully. **Not verified live (needs Telegram): the multi-step /anime conversation, /set_thumb photo save, /set_monitor entry creation, and the monitor multi-source loop — code-reviewed and compile/import-verified only.**

## 19. Naruto hardcoded channel batch REMOVED (4 Dec 2026, evening)

**User's instruction:** remove the Naruto-specific hardcoded batch; Naruto uploads will be managed through Telegram commands (`/anime`, `/set_channel`, `/set_monitor`) instead of hardcoded code.

**Removed:**
- `bot/config.py` — the Naruto settings block: `CHANNEL_ID`, `CHANNEL_SERIES_NAME`, `CHANNEL_SERIES_URL`, `CHANNEL_THUMB`, `CHANNEL_BATCH_START_EP`, `CHANNEL_BATCH_END_EP`, `CHANNEL_BATCH_PROGRESS_FILE`.
- `bot/services/workers/channel_batch.py` — deleted (the `seed_channel_batch()` auto-start).
- `main.py` — the `seed_channel_batch()` startup call removed.
- `channel_batch_progress.json` — deleted (Naruto progress file).
- `assets/naruto_channel_thumb.jpg` — deleted (only referenced by `CHANNEL_THUMB`).
- `bot/services/workers/batch.py` — the `is_channel_batch` propagation, the `mark_channel_episode_done` call, and the auto-stop at `CHANNEL_BATCH_END_EP` (`os._exit(0)`) removed.

**Kept:** `bot/services/workers/channel_upload.py` — the GENERAL channel-upload worker (needed for per-anime `/set_channel`); it no longer imports any Naruto config. The channel-upload default behaviour stays: when a channel is set for an anime (via `/set_channel`), that anime's uploads go to its channel and the DM is skipped — now driven by the per-anime setting, not hardcoded Naruto config. Verified: no `CHANNEL_ID` / `CHANNEL_SERIES*` / `CHANNEL_THUMB` / `CHANNEL_BATCH*` / `channel_batch` / `is_channel_batch` reference remains in any `.py` file.

**Note:** the Naruto batch currently running on the user's PC uses the OLD code and is unaffected by this change. After updating to this code, the user re-sets Naruto up via Telegram commands (`/set_channel -1004370655255 Naruto Shippuden`, `/set_thumb`, `/set_monitor` / `/anime`).

## Known leftovers (deliberately NOT changed)

- `get_content_key()` still uses Python `hash()` — keys change on
  every restart. Out of scope; noted in the earlier analysis.
- No duplicate check in `add_to_queue` — same URL twice still
  queues twice. Out of scope.
- The Codedew resolver now tries its Selenium fallback internally
  AND `process_task` has its own Selenium fallback — a failed
  resolve can launch Chrome twice. Only costs time on failures.
- Toono `Finder` no longer scrolls (no HTTP equivalent) — episodes
  that only appear after JS scrolling may be missed.
- `startup_diagnostics()` is dead code, preserved verbatim in
  `bot/handlers/admin/maintenance.py`.

## Deploy

```bash
pip install -r requirements.txt
cp .env.example .env   # fill API_ID / API_HASH / BOT_TOKEN
python main.py
```
Or deploy with the existing `Dockerfile` / `render.yaml` (unchanged).

## AnimeSalt direct URL (5 Dec 2026)

Pasting an AnimeSalt episode link (`https://animesalt.cx/episode/<slug>-<SxE>/`)
now downloads that episode. Before this, `detect_website()` did not know
`animesalt.cx`, so the link was unrecognised; AnimeSalt was only a fallback.
- `bot/config.py` — `animesalt` added to `SUPPORTED_WEBSITES`.
- `bot/services/scrapers/animesalt.py` — new `parse_animesalt_episode_url()`
  and `download_animesalt_episode_url()` (downloads every quality the
  episode table offers via MEGA); `fetch_animesalt_episode_files()` now
  reuses it. Verified live on the user's PC (Jujutsu Kaisen 2x2: 480p/720p/
  1080p MEGA links resolved and downloaded).
- `bot/handlers/users/urls.py` — `handle_url` `animesalt` branch (episode
  link queues that episode; series link queues the latest episode).
- `bot/services/workers/tasks.py` — `process_task` `animesalt` branch
  (calls `download_animesalt_episode_url`; the normal upload flow then
  takes over).
- MEGA progress monitor (same file): `download_mega_file()` now prints
  the growing file size + speed every 20s and warns after 60s with no
  growth (MEGA throttling). Added because a big 720p/1080p MEGA download
  prints nothing while it runs, so the log looked "stuck" after
  "480p done!" even though the download was progressing. Verified with a
  simulated slow download (monitor printed 3.00 MB, then 6.00 MB).
- PosixPath crash fix (5 Dec 2026): after all 3 qualities downloaded,
  `process_task` crashed with `'PosixPath' object has no attribute
  'lower'` in `process_downloaded_file` (`filepath.lower()`). Root cause:
  mega.py's `download_url` returns a `pathlib.Path`, and
  `_mega_download_sync` passed it through unchanged. Fixed in two places:
  `_mega_download_sync` now returns `str(path)`, and
  `process_downloaded_file` (`bot/utils/files.py`) normalises its input
  with `filepath = str(filepath)` so a Path can never crash it again.
  Verified: `process_downloaded_file(PosixPath)` works, and
  `_mega_download_sync` returns a `str`.

## Owner/admin lock-down + full wording rewrite (6 Dec 2026, user asked)

### Job 1 — premium users can no longer use owner/admin commands
Audit found the hole: `/gstatus` and `/cleanupspace` in
`bot/handlers/admin/broadcast.py` had NO guard at all, so any premium user
(Dani in the support group) could read the full global status and wipe the
download folders. Fixed per the audit table:
- `broadcast.py`: `/gstatus`, `/cleanupspace` — added `is_admin` guard
  ("Only admins can use this."). `/broadcast` + confirm/cancel callbacks
  unchanged (already `is_admin`).
- `maintenance.py`: `/domain` tightened `is_admin` -> `is_owner`
  ("Only the owner can use this."); `/dashboard` loosened `is_owner` ->
  `is_admin`. `/backup`, `/log`, `/update` unchanged.
- `moderation.py`: `/ban`, `/unban`, `/seeban` keep `is_admin` but the
  silent `return` is now a refusal reply ("Only admins can use this.").
  `/npcleanup` + callback unchanged.
- `premium.py`: `/pm`, `/repm` + `/pm_remov`, `/pmlist` tightened
  `is_admin` -> `is_owner`; `/free`, `/unfree` tightened to `is_owner`
  only (redundant extra check dropped). Old-bot fingerprint fixed:
  `Contact @RJGamer07 to renew` -> `Contact @dr_nginx to renew`.
- `admins.py`: `/reset` + its callback keep `is_owner` but silent return
  is now a refusal reply (message reply / `q.answer` alert).
  `/admin`, `/radmin`, `/seeadmin` unchanged.
- `manage.py`, `monitor.py` (user commands) and `callbacks/misc.py` help
  callbacks untouched on purpose. `restore.py` untouched (already
  `is_owner`-guarded).
- Verified by AST audit: every `filters.command` handler in
  `bot/handlers/admin/*.py` (excluding `restore.py`) contains `is_owner`
  or `is_admin` in its body.

### Job 2 — all bot wordings rewritten (simple words, fresh phrasing)
Every user-facing message across `bot/handlers/`,
`bot/services/workers/`, `bot/utils/help_text.py`, `bot/utils/captions.py`,
`bot/utils/status.py` and the reply texts in `bot/utils/access.py` was
rewritten in plain everyday words with fresh headings/sentence structure,
so nothing reads like the old bot anymore. Meaning is identical everywhere.
Untouched on purpose: the About screen text (`ABOUT_TEXT`, user's exact
words), the channel caption format (`channel_caption()`), the start-menu
buttons (About/Channels/Close), `Developed by **Lula Coder**` in
`callbacks/misc.py`, and `restore.py` entirely. Examples: `/start` welcome
"HEY {name} HOW ARE YOU / I am an advance powerful anime downloader
bot..." -> "Hi {name}! / I find anime in Hindi and send it to you...";
`/gstatus` "Global Status / Users: 10 / Series: 7 / Queue: 0/50" ->
"Bot Status / People using the bot: 10 / Anime being watched: 7 /
Waiting in line: 0 of 50"; "NEW EPISODES!" -> "Fresh Episodes Are Here!";
"Premium Required!" -> "You Need Premium To Use This Bot!".
Verified: `py_compile` OK on all 28 touched files; command names (45)
and `callback_data` values (35) identical before/after; `{placeholder}`
token sets identical per file; all URLs and @handles identical; no
`RJGamer07` string remains anywhere (excluding `restore.py`, unopened).
26 files changed, ~1576 diff lines. NOT pushed — user runs `git pull` +
restart on the VPS.

### Delivery choice DM / Channel / Both + /l0 lock + Lula Coder link (6 Dec 2026, user asked)
- **Delivery choice (Job 1):** when a user asks for an anime — /anime flow
  (after picking episodes, quick-pick buttons AND typed ranges), a direct
  anime link, or /batch — the bot now asks "Where Should I Send It?" with
  three buttons [DM] [Channel] [Both] BEFORE starting the download.
  Pending requests live in memory in `bot/utils/delivery_choice.py`
  (`pending_deliveries`, token = 10 hex chars, 180s expiry, callback_data
  `dl:<mode>:<token>`); the callback handler is
  `bot/handlers/users/delivery.py` (`delivery_callback`).
  - DM: file goes to the user's DM only, even if a channel is set
    (uploader skips channel lookup entirely for `delivery_mode='dm'`).
  - Channel: the REQUESTER's own set channel is resolved
    (`resolve_anime_channel(..., user_id=uid)`) and the bot must still be
    an admin there (`get_chat_member` check). No channel set -> "No channel
    is set for this anime. Set one first with /set_channel." and nothing
    starts. Not admin any more -> "The bot is not an admin in that
    channel." and nothing starts.
  - Both: `task.delivery_mode='both'` — DM upload runs, then the same file
    is also posted to the channel (no re-download; file-store cache hits
    also send the DM copy from the stored file_id). Channel upload failing
    still fails the task as before, no silent DM fallback.
  - /batch asks ONCE for the whole batch; the mode is copied to every
    episode task in `process_batch`.
  - Monitor is untouched — monitor tasks never ask, they auto-upload to
    each subscriber's own set channel exactly as before
    (`delivery_mode=None` = old behaviour everywhere).
  - Direct links: only anime links (Toono, RareAnimes, AnimeSalt,
    AnimeDubHindi) ask; generic file links (Swift, Codedew, GDFlix) queue
    straight to DM as before. `_set_task_channel` was replaced by
    `_set_task_series_slug` (slug only, no channel decision).
  - `destination_display()` shows "your DM and <channel link>" for Both.
- **Premium allowlist (Job 2):** `/l0` (leech) is the only non-anime user
  command, so it is now owner/admin only (`is_owner`/`is_admin` guard in
  `cmd_leech`, refusal "Only the owner and admins can use this."). All
  other user commands are anime-related and stay open to premium users;
  admin commands were already locked.
- **Lula Coder link (Job 3):** `callbacks/misc.py` back_main screen now
  shows `Developed by <a href="https://t.me/dr_nginx">Lula Coder</a>` and
  the edit uses `parse_mode=HTML` so the link works (the `**` markers in
  that text already rendered literally, so nothing else changed visually).
- Verified: `py_compile` OK on all 13 touched files; isolated stdlib-only
  test `/tmp/test_delivery_choice.py` — 21 passed, 0 failed (pending
  store + expiry + wrong-user, channel resolution incl. no-channel and
  not-admin, destination_display for dm/channel/both, Task default,
  uploader dm/channel/both/legacy modes, /l0 refusal + owner/admin pass).
  Files: new `bot/utils/delivery_choice.py`, `bot/handlers/users/delivery.py`;
  changed `bot/handlers/users/anime.py`, `urls.py`, `batch.py`, `leech.py`,
  `bot/handlers/callbacks/misc.py`, `bot/handlers/__init__.py`,
  `bot/database.py`, `bot/services/workers/uploader.py`, `batch.py`,
  `tasks.py`, `bot/utils/anime_settings.py`, `REFACTOR_NOTES.md`.
  NOT pushed — user runs `git pull` + restart on the VPS.

## Fixed — 6 Dec 2026, 18:25 IST (/log swallowed + delivery buttons stacked/coloured)

### Root cause of /log not working (PROVEN, not a guess)
Pyrogram 2.0.106's dispatcher stops after the FIRST matching handler in a
group (dispatcher.py: after a handler runs, `break`, unless
ContinuePropagation). The free-text handler `handle_text_input` in
`bot/handlers/users/input.py` is registered BEFORE `cmd_log`
(`maintenance.py` is imported later in `bot/handlers/__init__.py`), and its
filter `filters.text & filters.private & ~filters.command([...])` did NOT
exclude 'log' — so sending /log matched that handler, which silently fell
off the end with no reply, and `cmd_log` NEVER ran. Same latent bug for
/help and /pm_remov (also missing from the exclusion lists). `cmd_log`
itself was correct and is untouched.
- Fix: new shared constant `ALL_COMMANDS` in `bot/utils/commands.py`
  (47 entries, sorted, no duplicates) = all 45 menu commands from
  main.py's set_bot_commands PLUS every name from the old hardcoded
  exclusion lists, including 'repm' (alias) and 'validate' (kept even
  though no handler for it exists). All three free-text handlers now use
  `~filters.command(ALL_COMMANDS)`: `input.py` handle_text_input +
  auto_url_handler, `anime.py` anime_text_input. Nothing else in those
  handlers changed. A new command must be added to ALL_COMMANDS (and the
  menu) or the text handlers will swallow it again.
- Verified with REAL Pyrogram 2.0.106 (wheel installed in a venv;
  test-only ButtonStyle + InlineKeyboardButton.style shims because this VM
  has stock Pyrogram while the VPS runs Kurigram, which adds both — the bot
  already required Kurigram before this change): test
  `/tmp/test_log_filter.py` builds the real filter
  `filters.text & filters.private & ~filters.command(ALL_COMMANDS)` and
  evaluates it against fake private-chat messages — 21 checks passed,
  0 failed: /log, /help, /pm_remov, /anime, /start, /gstatus, /repm,
  /validate, /log@anime_shit_assbot and /LOG do NOT match; plain text and
  a toono.app URL DO match; group messages never match. It also asserts
  every BotCommand in main.py is in ALL_COMMANDS.

### Delivery buttons: stacked + coloured (user asked 6 Dec 18:22 IST)
- `bot/utils/delivery_choice.py`: `delivery_row(token)` now returns THREE
  rows, one button each, in order: [DM] GREEN success_btn
  (`dl:dm:<token>`), [Channel] BLUE primary_btn (`dl:channel:<token>`),
  [Both] RED danger_btn (`dl:both:<token>`). `delivery_kb(token)` returns
  `kb(delivery_row(token))`. callback_data format `dl:<mode>:<token>`
  unchanged; `bot/handlers/users/delivery.py` untouched.
- Caller fix: `bot/handlers/users/anime.py` was `kb([delivery_row(token),
  _nav_row()])` (would nest a list inside a row) — now
  `kb(delivery_row(token) + [_nav_row()])` = 3 delivery rows + Back/Close
  row. batch.py and urls.py use `delivery_kb(token)`, unchanged.
  `choice_text` and all other delivery logic untouched.
- Verified: test `/tmp/test_delivery_buttons.py` — 20 checks passed,
  0 failed (3 rows, 1 button each, SUCCESS/PRIMARY/DANGER styles in
  order, exact callback_data, delivery_kb structure, anime.py nesting
  gives 4 rows with Back+Close last, batch/urls still use delivery_kb).
- `py_compile` OK on all 4 changed files. Files: new
  `bot/utils/commands.py`; changed `bot/handlers/users/input.py`,
  `bot/handlers/users/anime.py`, `bot/utils/delivery_choice.py`,
  `REFACTOR_NOTES.md`. NOT pushed — user runs `git pull` + restart on
  the VPS.

## Fixed — 6 Dec 2026, 19:32 IST (typed /anime answers never reached the bot)

### The bug (PROVEN, not a guess)
Typing a season number or an episode range in the /anime flow (e.g. "18-21")
got NO reply at all — button taps worked, typed text never did. Evidence:
user typed "215 - 221" on 5 Dec 2026 and "18-21" three times on 6 Dec 2026
(18:06, 18:17, 19:30 IST), no reply each time.

Root cause: Pyrogram 2.0.106's dispatcher runs only the FIRST matching
handler in a group — after a handler runs it `break`s, unless the handler
raises `ContinuePropagation` (verified from the wheel source, and the same
holds for Kurigram 2.2.28 on the VPS). Registration order
(bot/handlers/__init__.py imports input.py before anime.py) is:
1. `handle_text_input` (input.py), 2. `auto_url_handler` (input.py),
3. `anime_text_input` (anime.py). All three share the filter
`filters.text & filters.private & ~filters.command(ALL_COMMANDS)`, so ANY
plain private text matched handler 1 first. When the text was not a URL /
rename-wait / meta-wait, handler 1 silently fell off the end and returned
None — the dispatcher broke, and `anime_text_input` NEVER ran. (The /log
bug fixed in the previous section was the same first-match-wins rule, but
with a missing exclusion; this one is the fallthrough of a handler that
does match.)

### The fix — Pyrogram's own mechanism, ContinuePropagation
- `bot/handlers/users/input.py` only (1 file):
  - `from pyrogram import ContinuePropagation, filters`.
  - `handle_text_input`: at the end, on the fallthrough path where NONE of
    its branches handled the message (not a URL, no rename-wait, no
    meta-wait), `raise ContinuePropagation` so the dispatcher moves on to
    the next handler. Its handled branches (URL -> handle_url, rename-wait,
    meta-wait incl. the "Time ran out" replies) still `return` normally,
    so a handled message still stops there — correct.
  - `auto_url_handler`: after the URL check, when the text is NOT a URL,
    `raise ContinuePropagation`. When it IS a URL it still calls
    handle_url and returns normally.
- `anime_text_input` untouched (it is the last text handler; nothing after
  it needs the text). No filter, exclusion list, cmd_log, or delivery-choice
  code changed.
- Text-handler audit (every `on_message` in the codebase): the ONLY
  `filters.text` message handlers are these three. All other on_message
  handlers are `filters.command(...)` (excluded from the text handlers by
  ALL_COMMANDS, so they never compete for plain text), plus one
  `filters.photo` handler (anime.py, thumbs) and one `filters.document`
  handler (admin/restore.py — untouched, not read). Nothing else can
  silently fall through on text another handler needs.

### Verified (test /tmp/test_continue_propagation.py, real Pyrogram 2.0.106)
Dispatch simulation using the REAL filter objects
(`filters.text & filters.private & ~filters.command(ALL_COMMANDS)`,
ALL_COMMANDS imported from the real bot file) and REAL Pyrogram Message
objects, with the dispatcher's real loop semantics (first-match-wins;
ContinuePropagation continues; anything else breaks). 10 checks, 0 failed:
- OLD behaviour, "18-21": only handle_text_input runs, anime handler
  never reached (bug reproduced).
- NEW behaviour, "18-21": reaches anime_text_input (3rd handler).
- NEW behaviour, URL text: first handler handles it, later ones do NOT run.
- NEW behaviour, "/log": NO text handler matches (command excluded).
- NEW behaviour, rename wait open: handled by first handler only (handled
  branches still stop propagation).
- NEW behaviour, season digit "2": reaches anime_text_input.
- AST check on the real fixed input.py: both handlers contain a top-level
  `raise ContinuePropagation`, and the import is present.
- Kurigram compatibility checked from the kurigram-2.2.28 wheel:
  ContinuePropagation is exported and the dispatcher has the same
  break-after-first-handler semantics, so the fix works on the VPS runtime.
- `py_compile` OK on the changed file. Files: changed
  `bot/handlers/users/input.py`, `REFACTOR_NOTES.md`. NOT pushed — user
  runs `git pull` + restart on the VPS. After pull+restart, typing "18-21"
  in the /anime flow must reach the delivery-choice prompt.

## /links + full menu (6 Dec 2026, user asked)

### /links <anime name>
New handler `bot/handlers/users/links.py` (`cmd_links`,
`filters.command("links")`). Same guards as /anime: banned check,
`premium_check`, cooldown, DM-only. Fuzzy search via
`search_anime()` (same 0.45 threshold); best candidate's slug builds
the three links with the existing helpers `toono_series_url`,
`animesalt_series_url`, `rareanimes_series_url` — no URL pattern was
invented. Toono's link is already verified (it came from Toono's own
search results); AnimeSalt and RareAnimes get a light existence check
(quick GET via `fetch_soup`) and a site whose page does not load is
named plainly with its link omitted. The reply (photo screen,
BOLD Gearscript heading + blockquote, single-row [Back][Close] via
`anime_back`/`anime_close` callbacks — no new callback handler; Back
with no anime session just goes home) shows the title, the three
links, and a "How to use" section: a `/batch` example built from the
matched anime's REAL Toono link and its REAL latest season/episode
(from `get_series_episodes`, e.g.
`/batch https://toono.app/series/naruto-shippuden S10 Ep 221`;
falls back to a `S1 Ep 1-3` format sample if the lookup fails), plus
the two numbering rules in one line each (Toono uses full episode
numbers; RareAnimes uses season episode numbers). `/links` alone
replies with the usage + example `/links naruto shippuden`; no match
replies "Nothing Found" and suggests checking the spelling.

### Wiring (all of it — a missed step is exactly how /log broke)
- `bot/handlers/__init__.py`: imports `links`.
- `main.py`: menu +`links` ("Find anime links on all sites").
- `bot/utils/commands.py`: `ALL_COMMANDS` +`links` (sorted position).
  Without this the three text handlers would swallow /links.
- `bot/utils/help_text.py`: `/links NAME` line in HELP_USER.

### Full menu (same change, user asked: put ALL commands in the menu)
Audit of every `filters.command` in the codebase: 44 single-string
handlers + `filters.command(["repm", "pm_remov"])` = 46 real command
names; the menu had 45 (only `repm` was missing). Added `repm` as
its own menu entry ("Remove premium from a user", same meaning as
pm_remov). Final menu: 47 entries (45 + links + repm), exactly equal
to the real handler commands. `validate` is deliberately NOT in the
menu: there is NO handler for it anywhere — it only exists in
ALL_COMMANDS as a guard so a stray /validate does not fall into the
text handlers. A menu entry for it would do nothing when tapped.
ALL_COMMANDS is now 48 entries (47 menu + validate).

### Verified (test /tmp/test_links.py, real kurigram 2.2.28 filter
machinery in /tmp/pyro_venv2 — the VPS runtime; semantics verified
equivalent to stock Pyrogram 2.0.106 earlier). 32 checks, 0 failed:
- Real text filter does NOT match "/links naruto", "/links",
  "/repm 123", "/log", "/help"; DOES match plain text and URLs.
- Menu count 47, no duplicates; menu == handler commands exactly;
  ALL_COMMANDS == menu + {"validate"} (48); "links" in both.
- Real `cmd_links` with mocked search: reply contains all three site
  links, the /batch example with the real Toono link + real S10 Ep 221,
  both numbering rules, and a single [Back][Close] nav row.
- No-name reply shows the `/links naruto shippuden` example;
  no-result reply says "Nothing Found".
- Site whose page check fails is named plainly and its link omitted.
- `py_compile` OK on all changed files. Files: new
  `bot/handlers/users/links.py`; changed `bot/handlers/__init__.py`,
  `main.py`, `bot/utils/commands.py`, `bot/utils/help_text.py`,
  `REFACTOR_NOTES.md`. NOT pushed — user runs `git pull` + restart
  on the VPS. After pull+restart, `/links naruto shippuden` must
  reply with the three site links plus the format example.

## Automatic quality top-up + web-playable transcode (6 Dec 2026, 20:50 IST)

### Bug 1 — monitor delivers only the qualities that exist at scan time
Overgeared S01E11: monitor detected it, channel got ONLY 360p; Blue
Box got all 3 qualities because all 3 were already up when it was
grabbed. Root cause, proven from code: `monitor.py` saves
`last_episode` BEFORE queueing the download task, so the episode is
never revisited; `Downloader.download()` only fetches qualities the
Swift multiquality page offers AT SCAN TIME (`offered_qualities`).
Sites publish 360p first and add 720p/1080p later, so an episode
grabbed early "succeeds" with just 360p and nobody ever comes back.

Fix — automatic top-up, no manual work:
- `bot/services/workers/monitor.py`: once an hour (`_topup_check()`,
  called at the end of each monitor cycle) re-checks episodes
  delivered in the last 24h with fewer than 3 qualities stored for
  their channel (derived from `db['file_store']` entries: key
  `slug|s<season>e<episode>|<quality>`, `saved_at`, `channel_id`).
  At most 3 episodes per run, at most one top-up per episode+channel
  per 12h (recorded in `db['topup_queued']`). For each candidate it
  re-finds the episode URL (Toono first, then RareAnimes — AnimeSalt
  is deliberately skipped, its downloader has no per-quality store
  skip) and queues a top-up `Task` (`task.topup = True`) to the same
  channel (matched per subscriber, per-user channels respected).
- `bot/database.py`: `Task.topup` and `Task.topup_nothing_new` flags.
- `bot/services/workers/tasks.py`: top-up tasks skip the
  episode-level file-store short-circuit (`_cached = None` when
  `task.topup`), never run the cross-source fallback chain (AnimeSalt
  would re-post stored qualities), and fail quietly (log only, no
  "Download didn't work" DM spam) via the `_fail()` helper. When the
  source offers only stored qualities, the task completes quietly as
  a no-op (`topup_nothing_new`).
- `bot/services/scrapers/aria_downloader.py`: for top-up tasks,
  `Downloader.download()` seeds `downloaded_qualities` from the
  file-store (`_stored_qualities_for_task`, exact per-quality lookups
  via new `lookup_file_entry_exact` in `bot/utils/file_store.py` —
  the plain lookup falls back to other qualities, which would be
  wrong here), so stored qualities are never re-downloaded or
  re-posted. `scan_quality_links` gained an optional `seen` set
  (`bot/services/scrapers/http.py`) recording every quality the page
  lists; when the page lists only stored qualities, the Selenium
  fallback is skipped and `task.topup_nothing_new` is set.
- Manual /anime and /batch paths are unchanged (same short-circuit,
  same fallback chain). Fully-delivered episodes trigger no top-up.

### Bug 2 — videos that won't play on Telegram Web
Blue Box S2 E09: Telegram Web shows exactly "Unfortunately, this
video can't be played on Telegram Web. Try opening it with our
desktop app instead." Desktop/phone apps play it. Root cause:
Telegram Web can only play what the browser decodes (H.264 + AAC in
MP4); that error means the file's codec isn't web-playable — almost
certainly HEVC/H.265 from the source. `validate_file` only checked
size + extension, never the codec, and the bot uploaded with
`supports_streaming=True` and no codec handling anywhere.

Fix — codec check + transcode before upload:
- `bot/utils/files.py`: `probe_codecs()` (ffprobe) and
  `ensure_web_playable()` — H.264+AAC files pass through untouched;
  anything else is re-encoded in place (libx264 crf 20, veryfast +
  AAC, faststart, same filename so captions/file-store keys never
  change). Subtitle streams are dropped on purpose (copying them
  into MP4 fails for most subtitle codecs). One global semaphore
  (max 1 concurrent transcode) protects the small VPS. If
  ffprobe/ffmpeg is missing or the transcode fails/times out, the
  ORIGINAL file is returned — the episode is never failed because
  of this step.
- `bot/services/workers/tasks.py`: after `valid_files` is computed
  and before upload, every file goes through `ensure_web_playable()`;
  `task.file_sizes` is recomputed afterwards.
- Already-posted Blue Box E09 is NOT fixed by this (the store holds
  a `file_id`, not the file) — it stays unplayable on web unless
  re-uploaded from a re-encoded file. Only newly uploaded episodes
  get the fix.

### Verified
- `/tmp/test_topup.py` (real modules, Kurigram 2.2.28 venv, fake
  local Swift page, fake db): 27 checks, 0 failed — candidate
  selection (360p-only recent episode only; fully-delivered and
  >24h-old episodes excluded), one top-up queued with the right
  flags/channel/site, throttle + 12h requeue guard, Downloader
  downloads ONLY 720p+1080p when 360p is stored / nothing + flag
  when all 3 are stored / Juicy-only 720p, process_task bypass
  (topup=True downloads + uploads the missing files; topup=False
  control returns from the store without downloading).
- `/tmp/test_web_playable.py` (real ffmpeg 8.1.2 + ffprobe, real
  generated media): 22 checks, 0 failed — H.264+AAC untouched
  (identical bytes), HEVC re-encoded to H.264+AAC in place,
  H.264+Opus re-encoded (audio branch), non-video file unchanged,
  missing ffprobe/ffmpeg keep the original, semaphore is 1.
- `py_compile` OK on all changed files. Files changed:
  `bot/utils/file_store.py`, `bot/services/scrapers/http.py`,
  `bot/services/scrapers/aria_downloader.py`, `bot/database.py`,
  `bot/utils/files.py`, `bot/utils/__init__.py`,
  `bot/services/workers/tasks.py`, `bot/services/workers/monitor.py`,
  `REFACTOR_NOTES.md`. NOT pushed — user runs `git pull` + restart
  on the VPS. After pull+restart, Overgeared E11's missing qualities
  should top up automatically in the channel within the next monitor
  cycles, and newly uploaded episodes should play on Telegram Web.

## /links examples fix (6 Dec 2026, user reported with screenshots)

- Bug: `/links overgeared` showed `/batch https://toono.app/series/overgeared
  S1 Ep 11` — a single episode. /batch's parser needs two numbers and a
  dash (`(?:[Ee]p\s*)?(\d+)\s*(?:-|to)\s*(\d+)`), so a user copy-pasting
  the example got "That episode range is not right". Also only Toono had
  an example.
- Fix (`bot/handlers/users/links.py` only): the "How to use" section now
  shows one example per site, all built from real lookups:
  - Toono: `/batch <url> S{season:02d} Ep {range}` — zero-padded season,
    range from `_batch_range(latest)`: `1-{latest}` when latest <=
    MAX_BATCH (imported from `bot.config`, same source as batch.py —
    never hardcoded), else the last 5 episodes. Overgeared (S1, latest
    11) now shows `S01 Ep 7-11`.
  - RareAnimes: `/batch <url> {range}` with season episode numbers and
    no season prefix (mirrors /batch's own help format), same range
    rule; only shown when the RareAnimes link was verified, else the
    fallback `/batch <url> 1-5`.
  - AnimeSalt: /batch does NOT support it, so no /batch line — instead
    the latest episode's real URL from
    `get_series_episodes("animesalt", ...)` ("send the episode link
    directly, e.g. ..."); if that lookup fails, a plain note saying to
    open the link, open an episode and send its link, and that /batch
    does not work for AnimeSalt.
  - Fallback example fixed to `S01 Ep 1-3`. Numbering-rule lines kept.
- Verified: `/tmp/test_links_examples.py` — 26 checks, 0 failed
  (Overgeared all-sites case, both examples parsed with batch.py's REAL
  regexes extracted from its source, range <= MAX_BATCH, small-number
  1-latest branch, all three fallbacks, no single-episode format
  anywhere). `/tmp/test_links.py` updated for the new example text
  (site-aware mock, Toono S10 Ep 217-221, RareAnimes 21-25, AnimeSalt
  episode URL) — 37 checks, 0 failed. `py_compile` OK. NOT pushed —
  user runs `git pull` + restart on the VPS. After pull+restart,
  `/links overgeared` must show the three examples and copy-pasting
  the Toono one must start the batch.

## Bot check: anime stopped arriving + font crash + top-up never ran (7 Dec 2026, 07:02 IST)

- Diagnosis (VPS, live bot PID 23020 on `6c173224`, log since 6 Dec 22:03
  restart): bot alive, monitor cycling, sites up, disk 48% used. All 7
  monitored anime are caught up (stored last_episode == latest found on
  the sites), so no new weekly episode exists to send — that part is
  normal. Three real bugs found:
- Bug 1 — `premium_check` crashes for every non-premium user
  (`bot/utils/access.py:107`): the 3 Dec reword made it call `font(...)`
  but `access.py` never imported `font`. 7 tracebacks in the log since
  the restart, from `/anime`, `/links`, `/batch`, `/set_channel`,
  `/set_monitor` — the user gets silence, no reply at all. Owner/admin/
  premium users never hit it (they return before the `font()` call).
- Fix (`bot/utils/access.py` only): added
  `from bot.utils.font import font`. `font.py` imports only `re`, so no
  circular import. Whole-codebase scan: this was the ONLY file calling
  `font()` without importing it.
- Bug 2 — quality top-up NEVER ran (`bot/services/workers/monitor.py`,
  `_topup_check`): it looked up the monitored entry with
  `normalize_slug(series_name) == slug`, but the file-store slug is the
  short series slug (`overgeared`) while `normalize_slug` of the title
  gives `overgeared-hindi-watch-download` (title carries a
  ` — Hindi Watch/Download` suffix). No match, silent `continue`, no log
  line ever. That is why Overgeared S01E11 stayed 360p-only (file-store
  entry has channel_id + saved_at set, so it WAS a valid candidate).
- Fix (`bot/services/workers/monitor.py` only): match the monitored
  key's slug (`multi_<slug>` for multi-site monitors, plain `<slug>`
  otherwise), keeping the title-slug comparison as a fallback.
- Bug 3 — Naruto backlog 263-500 lost (`bot/services/workers/monitor.py`,
  `monitor()`): when the monitor first saw Ep 500 it saved
  `last_episode = 500` BEFORE queueing, then queued everything at once;
  `add_to_queue` refuses past 50 slots, so only the first ~50 (215-264)
  were accepted and 265-500 were silently dropped. The 6 Dec 22:03
  restart then wiped the in-memory queue, and with `last_episode = 500`
  the monitor never re-detects the missing episodes. File-store proves
  it: Naruto ends at S12E262 (215-226 are 720p-only manual sends,
  227-262 all three qualities), Overgeared S1E11 only 360p.
- Fix (`bot/services/workers/monitor.py` only): new
  `MAX_NEW_PER_CYCLE = 10`. After sorting, if more than 10 new episodes
  exist the list is capped to the first 10 and `new_latest` /
  `new_season` are recomputed from the capped list (season only when the
  entry carries one, so the single-site branches keep their own
  `new_season`). `last_episode` now advances only past episodes actually
  queued, so the rest are picked up by the next cycles (~10 per cycle,
  ~238 episodes clear in a few hours in the background).
- VPS repair (done with the deploy): with the bot STOPPED, reset
  `multi_naruto-shippuden` in `database/main_db.pkl` to
  `last_episode = 262`, `last_season = 12` (the last delivered episode is
  S12E262 per file-store; episodes 215-262 are all present, so the reset
  re-detects exactly 263-500 with no gaps and no duplicates). Must be
  done while stopped — the running bot's in-memory db would overwrite it
  on the next save.
- Verified: `/tmp/test_botcheck_fixes.py` — 3 checks, 0 failed
  (premium_check with a fake message on the REAL code path: non-premium
  gets the premium reply, owner bypasses; top-up lookup execs the REAL
  lines from monitor.py against the real monitored keys/names — old code
  matched none, new code matches all three; cap execs the REAL cap lines
  against the synthetic Naruto 263-500 backlog — 10 queued, last_ep 272,
  season 13, next-cycle `is_new` predicate checked for gaps/dupes).
  `py_compile` OK for both files. After pull+restart, the first monitor
  cycle must queue Naruto 263-272 and the top-up must queue Overgeared
  S01E11 720p/1080p (check the log for `Top-up queued`).

## Toono failing — why, and the Selenium fix (7 Dec 2026, ~07:45 IST)

- Question from the user: "toono kal fail kyu hora tha" (why was Toono
  failing yesterday).
- Root cause, from the live VPS logs (old log `bot.log.before-069f9a66`
  and the new log after the 07:31 restart): Toono's SITE is NOT down.
  The Swift player page opens fine (`toono.app` ->
  `animetoonhindi.com/cdn/toonotron.php`), but the page is JS-rendered,
  so the bot's plain-HTTP quality scan finds nothing: `No NEW qualities
  found` on all 3 scan attempts -> `Total: 0 files` -> fallback reason
  `Download returned 0 files`. Same failure mode as the Dec 5 Ep 215
  case (hidden link fine, Juicy player read timed out, 0 files).
- The Selenium fallback — the path meant for exactly this — could not
  run at all: `No system chromedriver found. Set CHROMEDRIVER_PATH or
  install chromium-driver`. The VPS had NO Chrome and NO chromedriver
  installed (only unrelated `libchromaprint1`).
- The episodes still arrived because the fallback chain worked:
  RareAnimes found nothing (`No episodes found` — same JS-player
  issue), then AnimeSalt/MEGA gave the files (slower, but working).
- VPS fix, done 7 Dec 2026 (no repo change needed for this part):
  installed Google Chrome 158.0.8127.107 from Google's .deb
  (`/usr/bin/google-chrome-stable`) plus the matching chromedriver
  158.0.8127.107 to `/usr/local/bin/chromedriver` (a path
  `_chrome_service()` already checks). Ubuntu 24.04's
  `apt install chromium-driver` was NOT used — it is a snap wrapper and
  snapd cannot work in this Docker container.
- Second problem found while verifying: with the default DevTools-over-
  port mode, chromedriver SEGFAULTS on session creation in this
  container (`Segmentation fault (core dumped)` — curl got an empty
  reply, Python got `RemoteDisconnected`). Chromedriver's own log
  recommends pipe mode ("more reliable and more secure"). Verified via
  curl: `--remote-debugging-pipe` returns a real sessionId and the
  driver stays alive; port mode crashes every time.
- Fix (`bot/services/scrapers/chrome.py` only): one line in
  `get_chrome_options()` — `opts.add_argument("--remote-debugging-pipe")`.
  Safe on PC too (supported since Chrome 111). The bot needs a restart
  for it to take effect (module imported at startup).
- Verified: `py_compile` OK; curl session creation with pipe mode
  returns sessionId `97d73b44...`; chromedriver stays alive. After the
  deploy, watch the log for `[Selenium] ✅ 720p/1080p` lines on a Toono
  episode — that is the proof the Toono path works directly again
  instead of falling back to slow MEGA.

## Channel messages must not stay + MEGA % (7 Dec 2026, ~08:01 IST)

- User: "bot ka msg channel mei reh jaa raa raha hai wo nahi rehna
  chahiye, koi error bhi aaye toh bot mei aaye na ki channel mei" and
  "video percentage nahi dikhta channel mei bhi and dm mei bhi".
- Cause 1 (message stays): `_ChannelMirror.finish(False)` deliberately
  LEFT a one-line "Didn't work — see your DM" note in the channel on
  failure, and `_fail()` wrote the error text into the channel message
  too (`st.update` goes through the mirror to both DM and channel).
  Top-up tasks failing quietly in DM still left that note in the
  channel. Success deleted fine; failures stayed.
- Cause 2 (no %): the aria2 download and the uploader DO render
  `{bar} **{pct:.1f}%**` — but MEGA downloads (the AnimeSalt fallback,
  which is where most downloads go while Toono fails) never called
  `st.update` at all: mega.py has no progress callback and the
  `_monitor` in animesalt.py only printed size/speed to the LOG. Worse,
  `fetch_animesalt_episode_files(task, st)` received `st` and DROPPED
  it — `download_animesalt_episode_url` was called without it — so no
  progress path even existed for the fallback. The Telegram message
  (DM and channel mirror alike) froze at its pre-fallback text.
- Fix 1 (`bot/utils/status.py`, `bot/services/workers/tasks.py`):
  new `update_dm()` — on plain Status it is update(), on the mirror it
  updates DM only. `_fail()` now uses `update_dm(..., force=True)` (the
  force matters: Status throttles non-forced updates to 5s, so an error
  right after a progress update would otherwise be swallowed).
  The completion summary also goes through `update_dm`. `finish()`
  now DELETES the channel message on failure too — nothing the bot
  says ever stays in a channel; errors go to DM only.
- Fix 2 (`bot/services/scrapers/animesalt.py`): `download_mega_file`
  now takes `st` + `label`; the monitor reports the same bar + % +
  size/total + speed + ETA format as aria2 to `st` every 20s, so the %
  shows in DM and (via the mirror) in the channel during MEGA
  downloads. The total comes from MEGA's file info
  (`_mega_file_info_sync` = `Mega().login().get_public_url_info`,
  returns `{'size','name'}`, 20s cap, best-effort); without a total
  the message shows size + speed only, never a made-up %. `st` is now
  threaded through: `fetch_animesalt_episode_files` -> 
  `download_animesalt_episode_url` (label from the task's series name,
  or parsed from the URL) -> `download_mega_file`.
- Verified: `/tmp/test_channel_mirror_pct.py` — 6 checks, 0 failed
  (mirror deletes on failure and success, update_dm is DM-only, MEGA
  monitor reports a growing % to st with a fake growing file, no-total
  case shows size/speed with no fake %, st+label threading). The
  % test caught two real issues while being written: the 20s monitor
  never fires on a <20s download (test download made ~45s), and the
  non-forced `_fail` update would be throttled (fixed with force=True).
  `py_compile` OK for all three files.
- Note: messages already left in a channel by EARLIER failures (e.g.
  the E265 failed note) are not tracked by the bot and are NOT removed
  by this fix — they need a manual delete in Telegram. The fix only
  stops new ones from staying.

## Telegram live test + verification fixes (7 Dec 2026, ~08:12–08:30 IST)
User asked the assistant to use the bot on Telegram itself and fix
anything wrong. Telegram Web (signed in as Dani) + VPS log checks
found 6 real problems; all fixed here.

1. /help -> "User Commands" popped "Something went wrong!"
   Root cause (in the VPS log, twice): `400 MEDIA_CAPTION_TOO_LONG`
   — HELP_USER is ~1185 UTF-16 units after font(), over Telegram's
   1024-char media-caption limit, and /help replies are PHOTO
   messages. ADMIN (596) and OWNER (375) fit, so only the user list
   broke. Fix (bot/handlers/callbacks/misc.py): the help_user branch
   now keeps the photo with a short "full list below" caption and
   sends HELP_USER as a text message (4096-char limit) with the
   Rename/Metadata/Back buttons.
2. About screen showed "DEVELOPER:" with a blank value — the line
   was blank since it was first written (commit 2fbee89). Fix
   (bot/utils/help_text.py): Developer is now "Lula Coder" linked
   to t.me/dr_nginx, matching the "Developed by Lula Coder" line
   used everywhere else. No other About wording changed.
3. Monitor failure DM spam: when a source is down, every episode
   of a backlog fails the same way and _fail DM'd the owner once
   per episode — 10+ identical "Download didn't work" messages
   seen live in the DM. Fix (bot/services/workers/tasks.py): monitor
   (auto) tasks now fail quietly (log only), exactly like top-up
   tasks already did. Manual /anime and /batch tasks still DM their
   failures. Monitor tasks are flagged with task.monitor = True
   where they are queued (bot/services/workers/monitor.py).
4. "Fresh Episodes" alert mislabelled the season: new_season is the
   season of the NEWEST episode, so a batch starting at ep 393 was
   announced as "Season 22" (ep 500's season) when 393 is season
   19. Fix (monitor.py): the alert uses the first episode's season
   (alert_season); last_season tracking is unchanged.
5. RareAnimes domain stale: the bot output .buzz, which now
   redirects to .foo. Verified live that
   https://www.rareanimes.foo/overgeared/ serves the season page
   directly. Fix: RAREANIMES_BASE is now
   https://www.rareanimes.foo (bot/services/anime_search.py), the
   RareAnimes fallback URL in tasks.py, and the supported-sites
   string (also toono.in -> toono.app, dead since 5 Dec).
6. Restart wipes the backlog (the big one): last_episode is saved
   BEFORE the download tasks are queued, and the task queue lives
   only in memory — so the 07:58 and 08:09 restarts wiped the
   queued Naruto episodes while the monitor already counted
   263-382 as seen, and it would never retry them. Fix: a new
   hourly `_reconcile_check()` in monitor.py re-queues episodes
   at/below last_episode that have no file-store entry for a
   subscriber's channel (new helper episode_delivered_to_channel()
   in bot/utils/file_store.py), max 10/run, at most one re-queue
   per episode+channel per 6h so a source with no file is not
   hammered. Modelled on the existing _topup_check().

Why nothing has uploaded yet (measured, not guessed): Toono's
download pages for these episodes are EMPTY — Selenium loads the
Swift page fine (driver alive) but the liptron.php "MultiQuality -
Download" page has exactly one link (a promo) and zero
.download-options buttons, so there is nothing to download; the
Juicy player read times out too. MEGA (the AnimeSalt fallback) is
broken from this VPS: file-info worked once (347 MB for E270 480p)
then returned None, and a direct download wrote 0 bytes in 90s
then failed "Mismatched mac" — the MEGA API is flaky and file
downloads do not work from this VPS IP right now (likely
rate-limit/block). AnimeSalt has no download rows for the newest
episodes (18x381/382). So all three sources fail for the Naruto
backlog at the moment; the fixes above stop the spam, the wrong
labels and the queue loss, and the reconcile retries the backlog
as sources recover. A MEGA account login (instead of anonymous)
would raise MEGA's limits, but that needs the user's credentials
— not set up here.
- Tests: /tmp/test_telegram_fixes.py, 25 checks passed
  (caption-limit repro, handler text-message path, About value,
  monitor quiet-fail, alert season 19 not 22, RareAnimes .foo,
  file-store delivered check incl. cross-channel case, reconcile
  candidate filter). `py_compile` OK for all six changed files;
  monitor/misc/file_store modules import cleanly.

## /cancel fix + auto-download off (7 Dec 2026, ~09:18–09:30 IST)

User: "/cancel kaam ni karo" (screenshot: /cancel sent twice 09:17,
no reply at all, monitor still on "GETTING EPISODE 29x"), then
"ye apne aap episode mei lag jane wala hatao or normal karo" —
remove the thing that automatically latches onto episodes and
make it normal (manual downloads only).

Root cause (from the VPS log, not guessed): `cmd_cancel` (no args)
builds ONE message listing ALL the user's active tasks. With the
Naruto backlog dozens of monitor tasks were queued, so the message
exceeded Telegram's 4096-char limit and raised
`MessageTooLong` — twice in the log, at cancel.py:104, matching
the user's two /cancel attempts. Pyrogram logs "Unexpected
exception raised in MessageHandler" and the user sees nothing.
So /cancel never replied and nothing was stopped.

Fix, in `bot/handlers/users/cancel.py`:
- The task list is paginated: at most 8 tasks per message (well
  under 4096 chars). If more, it says "…and N more active tasks"
  and points at `/cancel all`. /cancel always replies now.
- New `/cancel all`: stops EVERY active task of the user
  (owner/admin: every active task) in one command, and pauses
  monitoring for the anime those tasks belong to, so the monitor
  does not queue the next batch right after. The reply names the
  paused anime and says `/set_monitor <name>` starts it again.
  Task -> monitor-key mapping uses the content_key prefix
  ('<key>_ep<ep>_<uid>', incl. top-up/reconcile tasks), falling
  back to the task's series slug; manual tasks match nothing.
- Single `/cancel <id>` unchanged. Help text gains a
  "/cancel all" line (HELP_USER is now 2490 UTF-16 units after
  font(), still under the 4096 text-message limit; it is sent as
  a text message since the caption fix).

Monitor pause, in `bot/services/workers/monitor.py`: the monitor
loop, `_topup_check` and `_reconcile_check` all skip entries with
`data.get('paused')`. A paused anime is fully quiet — no new
episodes queued, no top-ups, no reconcile re-queues.
Resume: `/set_monitor` clears the pause for that anime
(`bot/handlers/users/anime.py` multi path and
`bot/handlers/users/monitor.py` single-site path, both the
"already following" and the "added you" branches); a fresh
monitor entry is unpaused by default.

Deploy note: the code only makes the monitor RESPECT the flag.
To actually turn the auto-download off on the live bot, the
deploy also sets `paused=True` on EVERY `db['monitored']` entry
in the VPS pickle while the bot is stopped, then restarts. After
that the bot is "normal": manual /anime, /batch, direct links
and /l0 still work; nothing auto-downloads. The restart itself
also stops the currently running downloads (in-memory queue is
wiped) and the paused entries stop the monitor re-queueing them.
- Tests: /tmp/test_cancel_fix.py, 23 checks passed (pagination
  under 4096 with 25 tasks, first 8 shown + "17 more" + /cancel
  all hint, /cancel all stops 7 tasks and pauses exactly the two
  anime with tasks, overgeared NOT paused, task->key mapping
  incl. top-up and manual->None, single /cancel <id>, no-task
  reply, monitor paused skips in all three loops).
  `py_compile` OK for all five changed files.

## Thumbnails never show + /anime source select + download % + RareAnimes fix (7 Dec 2026, ~12:37–13:30 IST)

User (screenshot + text, 12:37 IST): thumbnail set still does not
show — only Naruto's shows; after `/anime <name>` a source-select
button must appear, then the normal process; download must show %
in channel and DM instead of only "extracting link"; "rare animes
k error fix kar dena".

### A. Thumbnails — root cause corrected (the first theory was wrong)

First theory (wrong): the thumbnails dir on the VPS is empty but
`db['user_thumbnails'][8747031526]` has 7 entries with file_ids, so
the files were deleted by the old uploader after the first upload
and `anime_thumb_path()` returning None lost the file_id. The fix
for that (file_id fallback + restore-on-download + never-delete
guard) was implemented — and then the user corrected it (13:01
IST): "restore karne ki jarurat nahi kyuki mene vps mei deploy
hone k baad bhi set thum karke dekha and naruto hi sirf aaya" —
he set a thumbnail AFTER the 15dc8087 deploy and it still did not
show. So restoring old files is pointless: a FRESHLY set
`/set_thumb` never takes effect.

Real root cause, verified live: `auto_cleanup()` in
`bot/services/workers/maintenance.py` deleted EVERY file in
`THUMB_DIR` older than `FILE_CLEANUP_TIME = 50` (seconds,
`bot/config.py:94`), running every 300s (started at
`main.py:148`). A `/set_thumb` file is therefore deleted within
~5 minutes of being saved. Live proof: 7 thumbnails restored on
the VPS at 12:51 IST (all valid JPEGs, `ok=7 fail=0`); by 12:56
IST `ls -la thumbnails/` showed the dir EMPTY again. The
uploader's never-delete guard could not help — the deletion
happens in the background maintenance loop, not in the uploader.

Why ONLY Naruto works: its thumb is a file_id in `db['thumbnails']`
(the `/thum` system, one entry: `-1004370655255 naruto shippuden`),
re-downloaded fresh to a temp `dl_` file at each upload.
`smart_thumb_match()` is a band-aid, not the fix.

The slug-mismatch prime suspect was DISPROVEN: `clean_anime_name`
+ `normalize_slug` on the real filenames all give
`welcome-to-demon-school-iruma-kun`, matching the `/set_thumb`
slug exactly (`'Welcome To Demon School! Iruma kun[S03E019][720p]
[Hindi].mp4'`, the `S03E019 720p` variant, and the dotted
`Welcome.to.Demon.School.Iruma-kun.S03E19.720p.Hindi.mp4` variant;
also `naruto-shippuden`, `overgeared`, `blue-box`). Live
file-store confirms 126 Iruma entries keyed
`welcome-to-demon-school-iruma-kun|s2e10|...`.

Fix, in `bot/utils/anime_settings.py` +
`bot/services/workers/maintenance.py` +
`bot/services/workers/uploader.py`:
- `persistent_thumb_paths()` (new, anime_settings): the absolute
  paths of every persistent `/set_thumb` file — per-user entries
  in `db['user_thumbnails']` and legacy per-anime entries in
  `db['thumbnails']`. The `/thum` system shares the legacy dict
  name but its values are `{name: file_id}` strings, so they are
  not paths and are skipped.
- `auto_cleanup()`'s file sweep extracted into testable
  `_sweep_old_files()` (maintenance), which skips exactly the
  persistent-thumb paths. DOWNLOAD_DIR cleaning unchanged; temp
  `auto_`/`dl_` thumbs are NOT in the set, so they are still
  cleaned; a file whose db entry was removed (`/delthum`) drops
  out of the set and is cleaned on the next cycle.
- Multi-slug lookup in the uploader: new
  `_resolve_thumb_for_upload(display_name, task, uid)` tries the
  filename slug first, then `task.series_slug` (covers odd source
  filenames), per slug the file on disk, else the stored file_id.
  `upload_all` uses it instead of the single-slug lookup.
- Kept from the first implementation as resilience: the file_id
  fallback (`anime_thumb_file_id`, `anime_thumb_entry_path`),
  restore-on-download (a re-downloaded per-anime thumb is copied
  back to its entry path, only when `thumb_id` is that anime's
  file_id; temp file removed), and the never-delete guard
  `_is_persistent_thumb()` — simplified 7 Dec to the single
  correct check (thumb == the db entry path); the earlier
  `thumb == thumb_id`-as-paths clause was removed because it
  would have protected a temp file if any caller ever passed one
  as thumb_id.
- NO thumbnail files were restored on the VPS (user said not to);
  the fix makes a fresh `/set_thumb` survive and be found.
- Tests: A1-A20 in /tmp/test_thumb_source_progress_rare.py
  (file_id fallback, guard incl. temp files, persistent-paths set,
  sweep keeps persistent/old files and deletes temp/download
  files, multi-slug resolve incl. no-task-slug and nothing-set,
  clean_anime_name on the real filenames) — all pass.

### B. /anime source-select button (bot/handlers/users/anime.py)

After `/anime <name>` (and the search), `_ask_source` shows
Toono / RareAnimes / AnimeSalt buttons (PRIMARY, Gearscript, no
emojis) + the Back/Close single row. `_apply_source` filters the
session's candidates to that site and stores it in the session
(`sess["source"]`); if the site has no candidate, one is built
lazily from the query slug and verified via `get_series_episodes`
— if that also finds nothing, the source screen comes back with
"Nothing on X — pick another source." Otherwise the flow is
exactly as before (auto-pick if 1 candidate or top score >= 0.85,
else the pick list via new `_show_pick_list`, then
season/episode/delivery). Session stage `source` added; Back from
pick (anime mode only) returns to source; callback regex extended
with `source`; `anime_source:` branch added. `/set_monitor` flow
unchanged (still stage `pick`). No new command (callbacks only).
- Tests: B1-B10 (screen buttons + nav row, no emojis, filter per
  site, lazy build, empty-source note, wrong-stage no-op,
  re-showable, callback data) — all pass.

### C. Download progress % in channel + DM (bot/services/scrapers/aria_downloader.py)

Root cause (from the live VPS log): Toono/Juicy downloads go
through `download_with_curl_cffi` -> `_curl_cffi_sync`, which
downloaded in chunks and printed only "curl_cffi download done"
at the end — it reported NO progress, so the status stayed on
"Extracting link..." for the whole download. The aria2 path
already updated `st.update` with `{bar} {pct}%` and the
`_ChannelMirror` already mirrors `st.update` to DM + channel.

Fix: `_curl_cffi_sync` (sync, runs in a thread) records progress
(total from Content-Length + downloaded bytes) into a shared
`prog` dict; the async `download_with_curl_cffi` polls it ~1/s
and calls `st.update` via new `Downloader._report_progress` with
the same aria2-style format (bar + % + size/total + speed + ETA,
series/season/episode/quality lines, cancel line), using new
`_download_progress_text`. Same for `download_with_http` (chunk
loop, also silent). Never a fake % when the total is unknown
(size/speed/elapsed only, no bar). First update is `force=True`
so it replaces the stale "Extracting link..." text the moment
downloading starts; `Status.update` throttles edits to 5s.
"Extracting link..." in `hybrid.py get_hidden` left as-is
(correct for its phase).
- Tests: C1-C10 (format, quality-count line, no fake % without
  total, forced first update, st=None no-op, real 8 MB downloads
  against a local throttled server for both curl_cffi and HTTP
  paths reporting %, no-Content-Length -> total None, % capped
  at 100) — all pass.

### D. RareAnimes error (bot/services/scrapers/finders.py, bot/services/workers/tasks.py, display strings)

Root cause, verified by live VPS probes: the finder was broken
two ways. (1) It looked for the episode number in the LINK TEXT,
but RareAnimes pages put the number in the HEADING above each
links block (`<p>Episode 01 – Legendary Class</p>` then
`<p>Hindi – [ WatchMultQuality ]...</p>`; the link text itself
has no number) — so every episode came back unnumbered and the
fallback could not match one. (2) `/naruto-shippuden/` is an
all-season INDEX page with only "Season N" links and zero episode
links — the finder returned `[]` for it. (Overgeared's own page
works: 11 eps, positional fallback.) One probe showed 0
WatchMultQuality links on the S10 page and a later probe showed
them present — discrepancy noted, cause unknown.

Fix: `RareAnimesFinder.get_info` rewritten — parses episode
numbers from the heading above each links block (document order,
same pattern as AnimeDubHindiFinder), falls back to link-text
regex then 1-based position; if the page is an all-season index
(no episode links), follows that show's own season links (href
contains `season-` + requested slug, cap 25, concurrent fetch
with semaphore 5) and aggregates. New helpers:
`_parse_episodes_from_soup`, `_season_links`, `_numbered`,
`_build_result`, `_content_div`; top-level `import asyncio`.
`_try_rareanimes_fallback` now matches (season, episode) when
the task has a season, else episode-only; docstring fixed.
Display-only `rareanimes.buzz` -> `rareanimes.foo` in
`bot/handlers/users/batch.py`, `urls.py`, `monitor.py`,
`manage.py`. Left alone: `anime_search.py:12` history note and
`config.py:121` detection-pattern list.

Known limitation (deliberate): RareAnimes eps are
season-numbered while Toono tasks carry absolute episode numbers,
so the fallback cannot match absolute episodes (test D14
documents this). NO cumulative absolute mapping was added
(wrong-episode risk).

Live verification on the VPS (this VM gets Cloudflare 403 from
`rareanimes.foo` via both plain aiohttp and curl_cffi, so the
live tests run there, not here): new `finders.py` transferred
(gzip+base64 heredoc, md5 verified) into a COPY of the deployed
tree at `/tmp/rare_new_bot` — the live bot was NOT touched.
`https://www.rareanimes.foo/overgeared/` -> 11 episodes, numbered
1–11, all zipper URLs. `https://www.rareanimes.foo/naruto-shippuden/`
-> followed 18 season pages, 393 episodes total, all 18 seasons,
S10 = 1..25, (10,19) zipper present, latest S18E33. S10 season
page directly -> 25 episodes, numbered 1..25.
- Tests: /tmp/test_thumb_source_progress_rare.py — D1-D5 parser
  unit tests and D13-D15 fallback-matcher tests pass locally;
  D6-D12 live tests SKIP on this VM (403) and were verified on
  the VPS as above.

- Tests (full run): /tmp/test_thumb_source_progress_rare.py,
  49 passed, 0 failed, 1 skipped (D6-D12, VPS-verified).
  `py_compile` OK for all changed files.
  Push manifest: push-paths-thumb-source-progress-rare.txt.
  NOT pushed to GitHub, NOT deployed to the VPS (parent to review).

## 7 Dec 2026 — MEGA % at download start, transcode %, RareAnimes download fixed

User tested Naruto S1 E8 via AnimeSalt/MEGA and RareAnimes (Naruto
Shippuden S2 E1) at 16:35 IST and reported three problems: (1) no %
during the MEGA download and no indication which episode is
downloading; (2) the re-encode step looks "stuck"; (3) RareAnimes
does not work at all. All three were real; the fixes are below.
NOT pushed to GitHub, NOT deployed to the VPS (parent to review).

### Issue 1 — MEGA download showed no % (animesalt.py)

Root cause: `download_mega_file`'s background `_monitor()` slept
20s before its FIRST tick, then polled every 20s. A quality
finishing in under 20s never showed a % at all — the user only ever
saw "GETTING IT FROM ANIMESALT (MEGA)...". The `st.update` path
itself was correct (it reaches DM + channel mirror) and the
per-quality label was already passed through; the monitor just
never fired in time.

Fix (`bot/services/scrapers/animesalt.py`):
- The monitor now fires the FIRST update IMMEDIATELY when the
  download starts (0%, label + total if known), with `force=True`
  (the "GETTING IT..." line landed <5s earlier and `Status`
  throttles non-forced updates to 5s, which would swallow it).
  Without a total it shows "Starting..." with no fake %.
- Poll interval 20s -> 5s (matches `PROGRESS_UPDATE_INTERVAL`).
- Stall warning threshold 3 checks -> 12 checks (60s at 5s
  intervals); message unchanged otherwise.
- `fetch_animesalt_episode_files` label now uses the CLEANED title
  (`clean_series_title`) — the raw RareAnimes title carried the
  "All Season Hindi - Tamil ..." suffix into the progress line.

Verified: /tmp/test_mega_transcode_rare.py M1-M3 — first update at
0.00s with 0%, periodic % updates [0.0, 60.0, 99.9] while a
simulated 10 MB download grew, no % at all when the total is
unknown. A real MEGA download on the VPS was NOT re-run for this
fix (MEGA is flaky from the VPS; the 16:35 user log shows it did
work for Naruto S1 E8 that afternoon). The first-update + 5s
polling is proven by the test; live % during a real MEGA download
still needs a user re-test after deploy.

### Issue 2 — re-encode looked "stuck" (files.py, tasks.py)

Root cause: `ensure_web_playable` ran ffmpeg with
`stdout=DEVNULL, stderr=PIPE` and `await proc.communicate()` — it
waited for the WHOLE transcode with NO progress reporting, so on
the CPU-only VPS a large HEVC/opus file looked frozen for minutes.
The transcode itself (libx264 crf 20 veryfast + AAC, faststart, in
place, same filename) is unchanged.

Fix:
- `bot/utils/files.py`: new `probe_duration(path)` (ffprobe
  `format=duration`, seconds or None); new `_parse_ffmpeg_time(line)`
  (parses `time=HH:MM:SS.xx` and `speed=…x` from an ffmpeg stderr
  line); new `_report_transcode_progress(...)` (calls `st.update`
  with bar + % + elapsed + speed when duration is known, else
  elapsed + speed only, never a fake %; `st.update` throttles to 5s
  so per-line calls are cheap).
- `ensure_web_playable(path, st=None)`: new optional `st` param;
  gets the duration first (only when `st` is given); replaces
  `communicate()` with a `_drain_stderr()` loop that reads stderr
  line by line, reports progress per line, then `await proc.wait()`
  (60s timeout) for the exit code; same 1800s timeout, same
  timeout/failure handling (kill + return original), same
  return-code/file checks.
- `bot/services/workers/tasks.py:652`: caller changed to
  `[await ensure_web_playable(f, st=st) for f in valid_files]` so
  the progress reaches DM and the channel mirror.

Verified: /tmp/test_mega_transcode_rare.py T1-T3 — ffmpeg time
parsing (5.0s/1.2x, 90.5s/0.9x, no-time line -> None), a real 6s
HEVC+opus sample re-encoded with % updates emitted (96.7% before
it finished — a 6s file transcodes too fast for more ticks; a real
file will show many more).

### Issue 3 — RareAnimes download failed (hybrid.py, tasks.py, animesalt.py, anime.py, anime_settings.py)

Evidence (user log, 16:35 IST): the NEW finder works (393 eps,
latest S18 Ep 33); user picked S2 E1; then the zipper page had no
data-url, the Toono fallback 404'd on
`naruto-shippuden-all-season-hindi`, and the AnimeSalt fallback
could not derive series/season/episode. Three separate bugs:

(a) Zipper page (`bot/services/scrapers/hybrid.py`): the
`animetoonhindi.com/zipper/?url=...` page is a JS-player page with
no `data-url`. Investigation (VPS, live): the zipper URL redirects
to a streambeta page that DOES have per-quality download buttons
in static HTML — `div#download-actions-container` with 4 `<button
data-dl-url="https://animetoonhindi.com/zipper/?url=…&m=…">`
("1080p · V1", "1080p · V2", "1080p · V3", "360p · 720p"). New
`_best_zipper_link(soup)` parses those buttons and returns the
highest-quality URL. `Resolver.get_hidden` now tries it after the
`data-url` loop finds nothing. NOTE: following a `data-dl-url`
returns a "Step 1 of 2 — Verifying Link Integrity" page (JS gate,
no form/meta-refresh/JS-redirect), so the direct path cannot
complete over plain HTTP — the fix makes `get_hidden` return a
real per-quality link and the Downloader attempt it, but the
RELIABLE delivery is the fixed fallback chain (b)+(c) below.
The embed player's Juicy data has routes with only `ping` (no
`links`), so the existing Juicy links API does not apply.

(b) Toono fallback slug (`bot/handlers/users/anime.py`,
`bot/utils/anime_settings.py`, `bot/services/workers/tasks.py`):
`_queue_anime_download` set `task.series_name` to the RareAnimes
finder title but NEVER set `task.series_slug` (Task defaults it to
`None`), so `_slug_for_task` fell back to the title and produced
`naruto-shippuden-all-season-hindi` (404). Fix: `anime.py` sets
`task.series_slug = slug` in both branches of
`_queue_anime_download`. New shared helpers in `anime_settings.py`
after `normalize_slug`: `clean_series_title(name)` (strips "All
Season(s)" + following language list, "Season \d+" suffix,
" - / – / — " language list, trailing language/dub words),
`clean_series_slug(slug)` (strips `-all-season…`,
`-season-<digit>`, trailing language words; a clean slug is
unchanged), `series_slug_from_title(name)`. `_slug_for_task` in
`tasks.py` now uses them (the local helpers first added to
`tasks.py` were removed in favour of the shared ones).
SECOND bug found live on the VPS while verifying (b): Toono numbers
multi-season shows ABSOLUTELY (Naruto Shippuden S2 = 33-53, so S2
E1 is episode 33), while the RareAnimes task carries the
SEASON-RELATIVE episode (1) — the exact `(season, episode)` match
in `_try_toono_fallback` could never fire for S2E1. Fix: if the
exact match fails, take the episode-th entry of that season in
episode order (the 1st entry of S2 is S2 E1 whatever the numbering
is). This also keeps the earlier 392684f1 limitation note honest:
the fallback now handles the absolute/relative mismatch for the
Toono direction.

(c) AnimeSalt fallback derivation
(`bot/services/scrapers/animesalt.py`):
`fetch_animesalt_episode_files` derived the slug ONLY from
`series_slug_from_toono_url(task.url)`. For a RareAnimes task
`task.url` is a zipper URL, so that returns `""` and it failed
with "cannot derive series/season/episode from task" even though
the task had season=2 and episode=1. Fix: when the Toono-URL
derivation returns empty, fall back to the task's `series_slug`
(cleaned via `clean_series_slug`) and, if that is empty, to
`series_slug_from_title(task.series_name)`; the existing
season/episode check then proceeds. The Toono-URL path is
unchanged for Toono tasks.

Verified:
- /tmp/test_mega_transcode_rare.py R1-R5, 25/25 passed (full
  run, 0 failed): R1 zipper data-dl-url extraction (best = 1080p),
  R2 clean slug/title, R3 `_slug_for_task` (suffixed title, suffixed
  series_slug, clean slug), R4 AnimeSalt derives
  `https://animesalt.cx/episode/naruto-shippuden-2x1/` from a
  RareAnimes task with label "Naruto Shippuden • S2 Ep 1", R5
  Toono fallback uses the clean slug and finds S2E1 as absolute
  episode 33 (`.../episode/naruto-shippuden-2x33/`).
- VPS end-to-end resolution with the NEW code (copy of the deployed
  tree at `/tmp/rare_fix_test`, live bot NOT touched): `get_hidden`
  on the real S2 E1 zipper URL returns a 1080p data-dl-url;
  `_slug_for_task` -> `naruto-shippuden`; Toono Finder returns 393
  eps and the fallback matching finds S2E1 at 2x33; AnimeSalt URL
  `.../naruto-shippuden-2x1/` correct.
- NOT proven end-to-end: a full RareAnimes S2 E1 download landing
  in a channel (the direct zipper path is JS-gated; the fallback
  chain is proven to RESOLVE correctly, and the Toono download path
  itself is unchanged and was proven by the Iruma-kun batch). A
  user re-test of RareAnimes S2 E1 after deploy is the final proof.
  Toono/AnimeSalt happy paths unchanged.

- Tests: /tmp/test_mega_transcode_rare.py, 25 passed, 0 failed.
  `py_compile` OK for all changed files (local + VPS test copy).
  Push manifest: push-paths-mega-transcode-rare-dl.txt.
  NOT pushed to GitHub, NOT deployed to the VPS (parent to review).
