



import re
from difflib import SequenceMatcher


def fmt_bytes(s):
    if s < 1024: return f"{s} B"
    elif s < 1024**2: return f"{s/1024:.2f} KB"
    elif s < 1024**3: return f"{s/1024**2:.2f} MB"
    return f"{s/1024**3:.2f} GB"

def fmt_time(s):
    if s < 0 or s > 86400: return "∞"
    elif s < 60: return f"{int(s)}s"
    elif s < 3600: return f"{int(s//60)}m {int(s%60)}s"
    return f"{int(s//3600)}h {int((s%3600)//60)}m"

def progress_bar(p, l=15):
    f = int(l * p / 100)
    return f"[{'█'*f}{'░'*(l-f)}]"

def clean_name(n):
    c = re.sub(r'\[.*?\]_?', '', n)
    return re.sub(r'\s+', ' ', c).strip()

def get_quality(n):
    n = n.lower()
    if "1080" in n: return "1080P FHD"
    if "720" in n: return "720P HD"
    if "480" in n: return "480P SD"
    if "360" in n: return "360P SD"
    return "Unknown"




def clean_anime_name(filename):
    name = str(filename)


    name = re.sub(r'\.(mp4|mkv|avi|webm|zip)$', '', name, flags=re.I)


    name = re.sub(r'^meta_\d+_', '', name)


    name = re.sub(r'\[.*?\]', '', name)


    cut = re.search(r'\s*S\d+\s*E\d+', name, re.I)
    if cut:
        name = name[:cut.start()]


    cut = re.search(r'\s*Season\s*\d+', name, re.I)
    if cut:
        name = name[:cut.start()]


    cut = re.search(r'\s*Episode\s*\d+', name, re.I)
    if cut:
        name = name[:cut.start()]


    cut = re.search(r'\s+\d+x\d+', name)
    if cut:
        name = name[:cut.start()]


    cut = re.search(r'\s+\d{3,4}[pP]', name)
    if cut:
        name = name[:cut.start()]


    cut = re.search(r'\s+(x264|x265|HEVC|AVC|AAC|WEB|BluRay|HDRip|10bit)', name, re.I)
    if cut:
        name = name[:cut.start()]


    cut = re.search(r'\s+(Hindi|English|Tamil|Telugu|Japanese|Korean|Multi|Dual|Dubbed|Esub|Sub)', name, re.I)
    if cut:
        name = name[:cut.start()]


    for tag in ['RareToonsIndia', 'Toono', 'AnimeDubHindi', 'RAI', 'RTI', 'HindiDub', 'toono.app']:
        name = re.sub(re.escape(tag), '', name, flags=re.I)


    if '_' in name:
        parts = name.split('_')
        clean_parts = []
        for i, part in enumerate(parts):
            part = part.strip()
            if i > 0 and re.match(r'^[a-z0-9\-]+$', part) and '-' in part:
                continue
            if part:
                clean_parts.append(part)
        name = ' '.join(clean_parts)


    name = re.sub(r'[\s_\-]+', ' ', name)
    name = re.sub(r'\[\s*\]', '', name)
    name = re.sub(r'\(\s*\)', '', name)
    name = name.strip(' _-.,')

    return name if name and len(name) > 1 else "Unknown"


def clean_anime_title_from_filename(filename):
    return clean_anime_name(filename)

def extract_season_episode_from_filename(filename):
    season = None
    episode = None


    se_match = re.search(r'S(\d+)\s*E(\d+)', filename, re.I)
    if se_match:
        season = int(se_match.group(1))
        episode = int(se_match.group(2))
        return season, episode


    season_match = re.search(r'Season\s*(\d+)', filename, re.I)
    ep_match = re.search(r'Episode\s*(\d+)', filename, re.I)

    if season_match:
        season = int(season_match.group(1))
    if ep_match:
        episode = int(ep_match.group(1))


    if not episode:
        ep_only = re.search(r'(?:E|Ep)(\d+)', filename, re.I)
        if ep_only:
            episode = int(ep_only.group(1))

    return season, episode

def clean_page_title(title):
    if not title:
        return "Unknown"
    title = re.sub(r'^(DOWNLOAD|Download|Watch|WATCH):\s*', '', title, flags=re.I)
    title = re.sub(r'^(Hindi|English|Tamil|Telugu|Dubbed)\s*-\s*', '', title, flags=re.I)
    title = re.sub(r'\s*(360|480|720|1080)[pP]?\s*(WEB-DL|BluRay|HDRip|WEBRip).*$', '', title, flags=re.I)
    title = re.sub(r'\s+', ' ', title).strip()
    return title

def get_key(url):
    m = re.search(r'/series/([^/]+)', url)
    return m.group(1) if m else None

def fuzzy(n, lst, t=0.68):
    best, r = None, 0
    for x in lst:
        s = SequenceMatcher(None, n.lower(), x.lower()).ratio()
        if s > r: best, r = x, s
    return (best, int(r*100)) if r >= t else (None, 0)

def parse_filename(filename):
    name = clean_name(filename)
    name = re.sub(r'\.(mp4|mkv|avi|webm)$', '', name, flags=re.I)
    original_name = name

    name = re.sub(r'\s*(360|480|720|1080)[pP]?\s*(SD|HD|FHD)?\s*', ' ', name)
    name = re.sub(r'\s+', ' ', name).strip()

    info = {
        'name': name,
        'season': None,
        'episode': None,
        'is_movie': False,
        'year': None
    }

    se_match = re.search(r'S(\d+)\s*E(\d+)', original_name, re.I)
    if se_match:
        info['season'] = int(se_match.group(1))
        info['episode'] = int(se_match.group(2))
        info['name'] = re.sub(r'\s*S\d+\s*E\d+.*', '', name, flags=re.I).strip()

    if not info['episode']:
        ep_match = re.search(r'[\s\-_](\d{1,4})\s*(?:360|480|720|1080|$)', original_name)
        if ep_match:
            info['episode'] = int(ep_match.group(1))
            info['name'] = re.sub(r'\s*[\-_]?\s*\d{1,4}\s*$', '', info['name']).strip()

    year_match = re.search(r'\((\d{4})\)', original_name)
    if year_match:
        info['year'] = int(year_match.group(1))
        info['is_movie'] = True
        info['name'] = re.sub(r'\s*\(\d{4}\)', '', info['name']).strip()

    if not info['episode'] and not info['season']:
        if info['year'] or 'movie' in original_name.lower():
            info['is_movie'] = True

    info['name'] = re.sub(r'\s+', ' ', info['name']).strip()
    if not info['name']:
        info['name'] = clean_name(filename.rsplit('.', 1)[0])

    return info
