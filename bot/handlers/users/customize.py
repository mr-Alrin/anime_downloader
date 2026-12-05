
import time

from pyrogram import enums, filters

from bot.bot_instance import bot
from bot.database import db, save_db
from bot.utils import apply_custom_caption, auto_correct_tags, fuzzy, premium_check
from bot.utils.font import font


@bot.on_message(filters.command("thum") & filters.reply)
async def cmd_thum(c, m):
    uid = m.from_user.id
    r = m.reply_to_message
    if not await premium_check(m): return
    if not r or not r.photo: return await m.reply(font("❌ Reply to image"))
    if len(m.command) < 2: return await m.reply(font("❌ `/thum Name`"))
    name = " ".join(m.command[1:])
    if uid not in db['thumbnails']: db['thumbnails'][uid] = {}
    if 'thumb_last_used' not in db: db['thumb_last_used'] = {}
    if uid not in db['thumb_last_used']: db['thumb_last_used'][uid] = {}

    db['thumbnails'][uid][name] = r.photo.file_id
    db['thumb_last_used'][uid][name] = time.time()
    save_db()
    await m.reply(font(f"✅ Thumbnail set: **{name}**"))

@bot.on_message(filters.command("seethum"))
async def cmd_seethum(c, m):
    uid = m.from_user.id
    if not await premium_check(m):
        return

    if uid not in db['thumbnails'] or not db['thumbnails'][uid]:
        return await m.reply(font("🖼️ **No thumbnails saved!**\n\nUse `/thum AnimeName` (reply to image) to set."))

    user_thumbs = db['thumbnails'][uid]


    if len(m.command) >= 2:
        search_name = " ".join(m.command[1:])


        if search_name in user_thumbs:
            thumb_id = user_thumbs[search_name]
            try:
                await c.send_photo(
                    m.chat.id,
                    thumb_id,
                    caption=font(f"🖼️ **Thumbnail:** {search_name}")
                )
                return
            except Exception as e:
                return await m.reply(font(f"❌ Failed to send: {str(e)[:50]}"))


        best_match, similarity = fuzzy(search_name, user_thumbs.keys(), t=0.5)
        if best_match:
            thumb_id = user_thumbs[best_match]
            try:
                await c.send_photo(
                    m.chat.id,
                    thumb_id,
                    caption=font(f"🖼️ **Thumbnail:** {best_match}\n\n💡 Searched: `{search_name}` ({similarity}% match)")
                )
                return
            except Exception as e:
                return await m.reply(font(f"❌ Failed to send: {str(e)[:50]}"))

        return await m.reply(font(f"❌ **Thumbnail not found:** `{search_name}`\n\nUse `/seethum` to see all thumbnails."))


    t = "🖼️ **Your Thumbnails:**\n\n"
    for i, name in enumerate(user_thumbs.keys(), 1):
        t += f"{i}. `{name}`\n"

    t += f"\n📊 **Total:** {len(user_thumbs)}"
    t += f"\n\n💡 View: `/seethum AnimeName` • Delete: `/delthum AnimeName`"

    await m.reply(font(t))

@bot.on_message(filters.command("delthum"))
async def cmd_delthum(c, m):
    uid = m.from_user.id
    if not await premium_check(m): return
    if len(m.command) < 2: return await m.reply(font("❌ `/delthum Name`"))
    name = " ".join(m.command[1:])
    if uid not in db['thumbnails'] or name not in db['thumbnails'][uid]:
        return await m.reply(font("❌ Not found"))
    del db['thumbnails'][uid][name]
    if uid in db.get('thumb_last_used', {}) and name in db['thumb_last_used'][uid]:
        del db['thumb_last_used'][uid][name]
    save_db()
    await m.reply(font(f"🗑️ Deleted: **{name}**"))





CAPTION_GUIDE = """📋 **CUSTOM CAPTION GUIDE**

🏷️ **FORMATTING TAGS**
`[B]`  → **Bold**
`[T]`  → _Italic_
`[M]`  → `Monospace`
`[Q]`  → Normal
`[S]`  → ~~Strikethrough~~
`[SP]` → ||Spoiler||

🔗 **VARIABLES**
`{f}`  → Filename
`{s}`  → Season Number
`{e}`  → Episode Number
`{q}`  → Video Quality
`{l}`  → Audio Language
`{sz}` → File Size
`{d}`  → Duration

✨ **TAG COMBINATIONS**
`[B+T]` → Bold + Italic
`[B+S]` → Bold + Strike
`[B+T+SP]` → Bold + Italic + Spoiler
`[B]` → Bold
`[SP+T]` → Spoiler + Italic

📝 **EXAMPLE TEMPLATE**
<code>/setcaption [B]🎬 {f}
╭━━━━━━━━━━━━━━━━━━━╮
│ 🏝️ Season: {s}
│ 📺 Episode: {e}
│ 🌐 Language: {l}
│ 📊 Quality: {q}
│ 📦 Size: {sz}
│ ⏱️ Duration: {d}
╰━━━━━━━━━━━━━━━━━━━╯
🔰 Join Channel</code>

📌 **HOW IT WORKS**
• Tag starts styling from its position
• Next tag stops previous style
• Variables auto-replace with data

💡 **AUTO-CORRECT**
`[b]` → `[B]`
`[bt]` → `[B+T]`
"""


DEFAULT_SERIES_CAPTION = """[B]🎬 {f}
╭━━━━━━━━━━━━━━━━━━━╮
│ 🏝️ Season: {s}
│ 📺 Episode: {e}
│ 🌐 Language: {l}
│ 📊 Quality: {q}
│ 📦 Size: {sz}
│ ⏱️ Duration: {d}
╰━━━━━━━━━━━━━━━━━━━╯"""

DEFAULT_MOVIE_CAPTION = """[B]🎬 {f}
╭━━━━━━━━━━━━━━━━━━━╮
│ 🍿 Type: Movie
│ 🌐 Language: {l}
│ 📊 Quality: {q}
│ 📦 Size: {sz}
│ ⏱️ Duration: {d}
╰━━━━━━━━━━━━━━━━━━━╯"""

@bot.on_message(filters.command("setcaption"))
async def cmd_setcaption(c, m):
    uid = m.from_user.id
    if not await premium_check(m):
        return


    if len(m.text.split(None, 1)) < 2:
        return await m.reply(font(CAPTION_GUIDE))


    template = m.text.split(None, 1)[1]


    corrected = auto_correct_tags(template)


    if 'captions' not in db:
        db['captions'] = {}

    db['captions'][uid] = corrected
    save_db()


    auto_correct_note = ""
    if corrected != template:
        auto_correct_note = "\n🔧 **Auto-Corrected Tags**"


    try:
        preview_styled = apply_custom_caption(
            corrected,
            file_name="Carnitrix",
            season="1",
            episode="1",
            language="Hindi, Tamil, Telugu, English",
            quality="720P HD",
            size_str="5.91 GB",
            duration_str="1:50:36"
        )
    except Exception as e:

        preview_styled = corrected
        preview_styled = preview_styled.replace('{f}', 'Carnitrix')
        preview_styled = preview_styled.replace('{s}', '1')
        preview_styled = preview_styled.replace('{e}', '1')
        preview_styled = preview_styled.replace('{q}', '720P HD')
        preview_styled = preview_styled.replace('{l}', 'Hindi, Tamil, Telugu, English')
        preview_styled = preview_styled.replace('{sz}', '5.91 GB')
        preview_styled = preview_styled.replace('{d}', '1:50:36')

        import re
        preview_styled = re.sub(r'\[.*?\]', '', preview_styled)


    code_start = "```"
    code_end = "```"


    try:
        await m.reply(font(f"""✅ **Caption Template Saved!**{auto_correct_note}

📝 **TEMPLATE**
{code_start}
{corrected}
{code_end}

👀 **PREVIEW**
{preview_styled}

💡 /seecaption | /delcaption
"""), parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True)
    except Exception as e:

        print(f"HTML parse error: {e}, trying Markdown")

        try:
            await m.reply(font(f"""✅ **Caption Template Saved!**{auto_correct_note}

📝 **TEMPLATE**
{code_start}
{corrected}
{code_end}

👀 **PREVIEW**
{preview_styled}

💡 /seecaption | /delcaption
"""), parse_mode=enums.ParseMode.MARKDOWN, disable_web_page_preview=True)
        except:

            await m.reply(font(f"""✅ Caption Template Saved!{auto_correct_note}

📝 TEMPLATE
{code_start}
{corrected}
{code_end}

👀 PREVIEW
{preview_styled}

💡 /seecaption | /delcaption
"""), disable_web_page_preview=True)

@bot.on_message(filters.command("seecaption"))
async def cmd_seecaption(c, m):
    uid = m.from_user.id
    if not await premium_check(m):
        return


    if uid not in db.get('captions', {}):
        return await m.reply(font("""ℹ️ **No Custom Caption Set**

You're using the default caption format. Set one with /setcaption.
"""))


    template = db['captions'][uid]


    try:
        preview_styled = apply_custom_caption(
            template,
            file_name="Carnitrix",
            season="1",
            episode="1",
            language="Hindi, Tamil, Telugu, English",
            quality="720P HD",
            size_str="5.91 GB",
            duration_str="1:50:36"
        )
    except Exception as e:
        print(f"Preview error: {e}")

        preview_styled = template
        preview_styled = preview_styled.replace('{f}', 'Carnitrix')
        preview_styled = preview_styled.replace('{s}', '1')
        preview_styled = preview_styled.replace('{e}', '1')
        preview_styled = preview_styled.replace('{q}', '720P HD')
        preview_styled = preview_styled.replace('{l}', 'Hindi, Tamil, Telugu, English')
        preview_styled = preview_styled.replace('{sz}', '5.91 GB')
        preview_styled = preview_styled.replace('{d}', '1:50:36')
        import re
        preview_styled = re.sub(r'\[.*?\]', '', preview_styled)


    code_start = "```"
    code_end = "```"


    try:
        await m.reply(font(f"""📋 **YOUR CUSTOM CAPTION**

📝 **TEMPLATE**
{code_start}
{template}
{code_end}

👀 **PREVIEW**
{preview_styled}

💡 /setcaption | /delcaption
"""), parse_mode=enums.ParseMode.HTML, disable_web_page_preview=True)
    except Exception as e:
        print(f"HTML failed: {e}, trying Markdown")

        try:
            await m.reply(font(f"""📋 **YOUR CUSTOM CAPTION**

📝 **TEMPLATE**
{code_start}
{template}
{code_end}

👀 **PREVIEW**
{preview_styled}

💡 /setcaption | /delcaption
"""), parse_mode=enums.ParseMode.MARKDOWN, disable_web_page_preview=True)
        except:
            await m.reply(font(f"""📋 YOUR CUSTOM CAPTION

📝 TEMPLATE
{code_start}
{template}
{code_end}

👀 PREVIEW
{preview_styled}

💡 /setcaption | /delcaption
"""), disable_web_page_preview=True)

@bot.on_message(filters.command("delcaption"))
async def cmd_delcaption(c, m):
    uid = m.from_user.id
    if not await premium_check(m):
        return

    if uid not in db.get('captions', {}):
        return await m.reply(font("""ℹ️ **No Custom Caption!**

You're already using the default caption format.
"""))

    del db['captions'][uid]
    save_db()

    await m.reply(font("""✅ **Custom Caption Deleted!**

Now using the default caption format.
"""))
