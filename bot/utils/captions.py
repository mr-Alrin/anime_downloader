





import os
import re

from bot.database import db
from .formatting import (
    clean_anime_title_from_filename,
    extract_season_episode_from_filename,
    fmt_bytes,
    fuzzy,
    parse_filename,
)
from .media import fmt_dur, get_audio_language, get_real_quality


def clean_unwanted_tags(filename, user_id=None):
    result = filename


    default_patterns = [
        r'\[RTI\]',
        r'\[RareToonsIndia\]',
        r'RareToonsIndia',
        r'\[Toono\]',
        r'\[toono\]',
        r'Toono\.in',
        r'toono\.in',
        r'Toono',
        r'toono',
        r'\[HindiDub\]',
        r'\[Hindi\s*Dub\]',
        r'\[Dubbed\]',
        r'\[RAI\]',
        r'\[rai\]',
        r'RAI',
    ]


    for pattern in default_patterns:
        result = re.sub(pattern, '', result, flags=re.IGNORECASE)


    if user_id and user_id in db.get('rename_rules', {}):
        for rule in db['rename_rules'][user_id]:
            try:
                escaped_rule = re.escape(rule)
                result = re.sub(escaped_rule, '', result, flags=re.IGNORECASE)
            except Exception as e:
                print(f"Rename rule error: {e}")
                result = result.replace(rule, '')


    result = re.sub(r'_+', '_', result)
    result = re.sub(r'\s+', ' ', result)
    result = re.sub(r'_\s', '_', result)
    result = re.sub(r'\s_', '_', result)
    result = re.sub(r'\[\s*\]', '', result)
    result = re.sub(r'-\s*-', '-', result)
    result = re.sub(r'\s*-\s*-\s*', ' - ', result)
    result = result.strip('_ -')

    return result





def auto_correct_tags(text):
    def uppercase_single_tag(match):
        return '[' + match.group(1).upper() + ']'

    text = re.sub(r'\[([btmqsn])\]', uppercase_single_tag, text, flags=re.IGNORECASE)
    text = re.sub(r'\[sp\]', '[SP]', text, flags=re.IGNORECASE)

    def fix_url_tag(match):
        return f"[U:{match.group(1)}]"
    text = re.sub(r'\[u:([^\]]+)\]', fix_url_tag, text, flags=re.IGNORECASE)

    def fix_combo_no_plus(match):
        inner = match.group(1).upper()
        if '+' not in inner and ':' not in inner:
            valid_chars = ['B', 'T', 'M', 'Q', 'S']
            chars = list(inner)
            if all(c in valid_chars for c in chars) and len(chars) >= 2:
                return '[' + '+'.join(chars) + ']'
        return '[' + inner + ']'

    text = re.sub(r'\[([BTMQSbtmqs]{2,})\]', fix_combo_no_plus, text, flags=re.IGNORECASE)

    def fix_sp_combo(match):
        before = match.group(1).upper() if match.group(1) else ''
        after = match.group(2).upper() if match.group(2) else ''
        parts = []
        if before:
            parts.extend(list(before))
        parts.append('SP')
        if after:
            parts.extend(list(after))
        return '[' + '+'.join(parts) + ']'

    text = re.sub(r'\[([BTMQS]*)SP([BTMQS]*)\]', fix_sp_combo, text, flags=re.IGNORECASE)

    def fix_url_combo(match):
        prefix = match.group(1).upper()
        url = match.group(2)
        if prefix:
            parts = list(prefix)
            return '[' + '+'.join(parts) + '+U:' + url + ']'
        return '[U:' + url + ']'

    text = re.sub(r'\[([BTMQS]*)U:([^\]]+)\]', fix_url_combo, text, flags=re.IGNORECASE)

    def normalize_tag_spacing(match):
        inner = match.group(1)
        inner = re.sub(r'\s*\+\s*', '+', inner)
        inner = inner.strip()
        return '[' + inner + ']'

    text = re.sub(r'\[\s*([^\]]+?)\s*\]', normalize_tag_spacing, text)

    def uppercase_combo(match):
        inner = match.group(1)
        parts = inner.split('+')
        fixed_parts = []
        for p in parts:
            p = p.strip()
            if p.lower() in ['b', 't', 'm', 'q', 's', 'sp']:
                fixed_parts.append(p.upper())
            elif p.lower().startswith('u:'):
                fixed_parts.append('U:' + p[2:])
            else:
                fixed_parts.append(p.upper())
        return '[' + '+'.join(fixed_parts) + ']'

    text = re.sub(r'\[([^\]]*\+[^\]]*)\]', uppercase_combo, text)
    return text


def parse_styled_caption(template):
    try:
        template = auto_correct_tags(template)
        tag_map = {
            'B': ('<b>', '</b>'),
            'T': ('<i>', '</i>'),
            'M': ('<code>', '</code>'),
            'Q': ('<blockquote>', '</blockquote>'),
            'S': ('<s>', '</s>'),
            'SP': ('<tg-spoiler>', '</tg-spoiler>'),
        }

        tag_pattern = r'\[((?:[BTMQS]|SP)(?:\+(?:[BTMQS]|SP))*(?:\+U:[^\]]+)?|U:[^\]]+)\]'
        matches = list(re.finditer(tag_pattern, template, re.IGNORECASE))

        if not matches:
            return template

        result = []
        first_match = matches[0]
        if first_match.start() > 0:
            result.append(template[:first_match.start()])

        for i, match in enumerate(matches):
            tag_end = match.end()
            tag_content = match.group(1).upper()

            if i + 1 < len(matches):
                text_end = matches[i + 1].start()
            else:
                text_end = len(template)

            text = template[tag_end:text_end]
            if not text:
                continue

            styles = []
            url = None
            url_match = re.search(r'U:([^\+\]]+)', tag_content)
            if url_match:
                url = url_match.group(1).strip()
                tag_content = re.sub(r'\+?U:[^\+\]]+', '', tag_content)
                tag_content = tag_content.strip('+')

            if tag_content:
                for style in tag_content.split('+'):
                    style = style.strip().upper()
                    if style in tag_map:
                        styles.append(style)

            styled_text = text
            if url:
                if not url.startswith('http://') and not url.startswith('https://') and not url.startswith('tg://'):
                    url = 'https://' + url
                styled_text = f'<a href="{url}">{styled_text}</a>'

            for style in styles:
                if style in tag_map:
                    open_tag, close_tag = tag_map[style]
                    styled_text = f'{open_tag}{styled_text}{close_tag}'

            result.append(styled_text)

        return ''.join(result)

    except Exception as e:
        print(f"Parse error: {e}")
        return re.sub(r'\[.*?\]', '', template)


def apply_caption_variables(template, file_name, season, episode, language, quality, size_str, duration_str):
    caption = template
    file_name = str(file_name) if file_name else "Unknown"
    season = str(season) if season else "N/A"
    episode = str(episode) if episode else "N/A"
    language = str(language) if language else "Unknown"
    quality = str(quality) if quality else "Unknown"
    size_str = str(size_str) if size_str else "Unknown"
    duration_str = str(duration_str) if duration_str else "Unknown"

    caption = re.sub(r'\{f\}', file_name, caption, flags=re.IGNORECASE)
    caption = re.sub(r'\{s\}(?!z)', season, caption, flags=re.IGNORECASE)
    caption = re.sub(r'\{e\}', episode, caption, flags=re.IGNORECASE)
    caption = re.sub(r'\{l\}', language, caption, flags=re.IGNORECASE)
    caption = re.sub(r'\{q\}', quality, caption, flags=re.IGNORECASE)
    caption = re.sub(r'\{sz\}', size_str, caption, flags=re.IGNORECASE)
    caption = re.sub(r'\{d\}', duration_str, caption, flags=re.IGNORECASE)
    # Safety net (5 Dec 2026): a template must never leak a raw
    # {S} / {E} / {Q} / {SZ} / {D} / {F} / {L} placeholder to Telegram.
    # Any placeholder left after the replacements above (e.g. an
    # unknown {X}) is replaced with 'N/A' instead of being posted raw.
    caption = re.sub(r'\{[a-z]{1,2}\}', 'N/A', caption, flags=re.IGNORECASE)
    return caption


def apply_custom_caption(template, file_name, season, episode, language, quality, size_str, duration_str):
    try:
        caption = apply_caption_variables(
            template, file_name, season, episode,
            language, quality, size_str, duration_str
        )
        caption = parse_styled_caption(caption)
        return caption
    except Exception as e:
        print(f"Caption error: {e}")
        caption = template
        # Fallback replacements must be case-insensitive too — the old
        # fallback used lowercase-only .replace(), so an uppercase
        # template ({S}, {E}, {Q}...) was posted raw to Telegram.
        caption = re.sub(r'\{f\}', str(file_name), caption, flags=re.IGNORECASE)
        caption = re.sub(r'\{s\}(?!z)', str(season), caption, flags=re.IGNORECASE)
        caption = re.sub(r'\{e\}', str(episode), caption, flags=re.IGNORECASE)
        caption = re.sub(r'\{l\}', str(language), caption, flags=re.IGNORECASE)
        caption = re.sub(r'\{q\}', str(quality), caption, flags=re.IGNORECASE)
        caption = re.sub(r'\{sz\}', str(size_str), caption, flags=re.IGNORECASE)
        caption = re.sub(r'\{d\}', str(duration_str), caption, flags=re.IGNORECASE)
        caption = re.sub(r'\{[a-z]{1,2}\}', 'N/A', caption, flags=re.IGNORECASE)
        caption = re.sub(r'\[.*?\]', '', caption)
        return caption

def make_caption(anime_name, filepath, size, duration, user_id=None, clean_filename=None):
    info = parse_filename(os.path.basename(filepath))
    quality = get_real_quality(filepath)
    language = get_audio_language(filepath)

    raw_name = clean_filename if clean_filename else os.path.basename(filepath)
    display_name = clean_anime_title_from_filename(raw_name)

    if not display_name or display_name in ["Unknown", "Direct Download", "Download", ""]:
        display_name = clean_anime_title_from_filename(anime_name)

    if not display_name or display_name in ["Unknown", ""]:
        display_name = anime_name

    file_season, file_ep = extract_season_episode_from_filename(raw_name)

    season = file_season or info.get('season') or 'N/A'
    episode = file_ep or info.get('episode') or 'N/A'
    size_str = fmt_bytes(size)
    duration_str = fmt_dur(duration)

    if user_id and user_id in db.get('captions', {}):
        template = db['captions'][user_id]
        styled_caption = apply_custom_caption(
            template, display_name, season, episode,
            language, quality, size_str, duration_str
        )
        return styled_caption

    if info.get('is_movie'):
        cap = f"""🎬 {display_name}
╭━━━━━━━━━━━━━━━━━━━╮
│ 🍿 Type: Movie
│ 🌐 Language: {language}
│ 📊 Quality: {quality}
│ 📦 Size: {size_str}
│ ⏱️ Duration: {duration_str}
╰━━━━━━━━━━━━━━━━━━━╯"""
    else:
        cap = f"""🎬 {display_name}
╭━━━━━━━━━━━━━━━━━━━╮
│ 🏝️ Season: {season}
│ 📺 Episode: {episode}
│ 🌐 Language: {language}
│ 📊 Quality: {quality}
│ 📦 Size: {size_str}
│ ⏱️ Duration: {duration_str}
╰━━━━━━━━━━━━━━━━━━━╯"""

    return cap

def smart_thumb_match(anime_name, user_thumbs):
    if not user_thumbs:
        return None

    if anime_name in user_thumbs:
        return user_thumbs[anime_name]

    best_match, similarity = fuzzy(anime_name, user_thumbs.keys(), t=0.68)
    if best_match:
        return user_thumbs[best_match]

    name_parts = anime_name.lower().split()[:2]
    for thumb_name in user_thumbs.keys():
        thumb_parts = thumb_name.lower().split()[:2]
        if name_parts and thumb_parts and name_parts[0] == thumb_parts[0]:
            return user_thumbs[thumb_name]

    return None
