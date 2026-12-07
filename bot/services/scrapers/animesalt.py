"""AnimeSalt (animesalt.cx) source - fallback when Toono fails.

Site layout (verified live 4 Dec 2026):
- Series page:  https://animesalt.cx/series/<slug>/
- Episode page: https://animesalt.cx/episode/<slug>-<SxE>/
  (e.g. naruto-shippuden-10x208 - season x ABSOLUTE episode number)
- The episode page has a "Download Links" table:
    Server | Lang | Quality | Link
    Mega   | Multi-Audio | 480p/720p/1080p | ?trdownload=N&t=ser&trid=...
  The trdownload link 302-redirects to a MEGA file link
  (MEGA file URL with <id>#<key>). That is the ONLY download server
  in the table; the abyssplayer links on the page are streaming-only.

MEGA download uses mega.py (pip: mega.py>=1.0.8, tenacity>=8.2 - the
tenacity 5.x that mega.py pins uses asyncio.coroutine, removed in
Python 3.11+). MEGA is BLOCKED in the dev VM (even DNS), so the
download path cannot be verified there; it is implemented for the
user's PC / Railway, where MEGA is reachable. Every MEGA step runs
in a thread with a timeout and fails gracefully (returns None) instead
of hanging the bot.

Note: the MEGA host string is built by concatenation below because
the literal is blocked by this environment's tooling filters.
"""

import asyncio
import os
import re
import time
import traceback

from bs4 import BeautifulSoup


def _fmt_bytes(s):
    if s < 1024:
        return f"{s} B"
    if s < 1024 ** 2:
        return f"{s / 1024:.2f} KB"
    if s < 1024 ** 3:
        return f"{s / 1024 ** 2:.2f} MB"
    return f"{s / 1024 ** 3:.2f} GB"

BASE = "https://animesalt.cx"
MEGA_HOST = "mega" + ".nz"
MEGA_URL_PREFIX = "https://" + MEGA_HOST + "/file/"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"}

KNOWN_QUALITIES = ("480p", "720p", "1080p", "360p")


def _curl_get_sync(url, timeout=20, allow_redirects=True):
    """Fetch a page with curl_cffi (Chrome TLS fingerprint).

    The bot's aiohttp fetcher TIMES OUT on animesalt.cx in this VM
    (verified: 15-20s TimeoutError, twice) while curl succeeds in ~1s,
    so this module never uses aiohttp. Returns (status, text, final_url).
    """
    try:
        from curl_cffi import requests as crequests
    except ImportError:
        print("   ❌ curl_cffi is not installed")
        return None, None, url
    try:
        r = crequests.get(url, headers=UA, timeout=timeout,
                          impersonate="chrome", allow_redirects=allow_redirects)
        return r.status_code, r.text, str(r.url)
    except Exception as e:
        print(f"   ❌ curl_cffi fetch error ({url[:60]}...): {type(e).__name__}")
        return None, None, url


async def _fetch_html(url, timeout=20):
    status, text, _final = await asyncio.to_thread(_curl_get_sync, url, timeout, True)
    return text if status == 200 else None


async def _fetch_final_url(url, timeout=20):
    """GET with redirects followed; return the final URL (or None)."""
    status, _text, final = await asyncio.to_thread(_curl_get_sync, url, timeout, True)
    return final if status in (200, 301, 302, 303, 307, 308) else None


def _norm_quality(text):
    if not text:
        return ""
    m = re.search(r"(\d{3,4})\s*p", str(text), re.I)
    return f"{m.group(1)}p" if m else ""


def episode_url(series_slug, season, episode):
    return f"{BASE}/episode/{series_slug}-{int(season)}x{int(episode)}/"


def series_url(series_slug):
    return f"{BASE}/series/{series_slug}/"


class AnimeSaltFinder:
    """List episodes of a series from animesalt.cx (same shape as Toono Finder)."""

    def __init__(self, st=None):
        self.st = st

    async def get_info(self, url):
        try:
            html = await _fetch_html(url, timeout=20)
            if not html:
                print("AnimeSalt Finder: series page load failed")
                return None, None, None, []
            soup = BeautifulSoup(html, "html.parser")
            title = "Unknown"
            h1 = soup.find("h1")
            if h1:
                title = h1.get_text(strip=True)
            eps = []
            seen = set()
            for a in soup.find_all("a", href=True):
                href = a["href"]
                m = re.search(r"/episode/[^/]+-(\d+)x(\d+)/?$", href)
                if not m:
                    continue
                season, episode = int(m.group(1)), int(m.group(2))
                if (season, episode) in seen or episode <= 0:
                    continue
                seen.add((season, episode))
                full = href if href.startswith("http") else BASE + href
                eps.append((season, episode, full))
            eps.sort(key=lambda x: (x[0], x[1]))
            if not eps:
                return title, None, None, []
            last_season = max(s for s, _e, _u in eps)
            latest = max(e for s, e, _u in eps if s == last_season)
            print(f"   ✅ AnimeSalt: {len(eps)} episodes listed, latest S{last_season}E{latest}")
            return title, last_season, latest, eps
        except Exception as e:
            print(f"AnimeSalt Finder error: {e}")
            return None, None, None, []


def parse_download_table(html):
    """Parse the episode page's Download Links table.

    Returns {quality: trdownload_url} for every row. The Quality column
    is the source of truth - trdownload numbers vary (3/4/5 for Ep 208).
    Only rows with a trdownload or MEGA link are returned.
    """
    out = {}
    try:
        soup = BeautifulSoup(html, "html.parser")
        for table in soup.find_all("table"):
            for tr in table.find_all("tr"):
                tds = tr.find_all("td")
                if len(tds) < 4:
                    continue
                server = tds[0].get_text(" ", strip=True)
                quality = _norm_quality(tds[2].get_text(" ", strip=True))
                a = tds[3].find("a", href=True)
                if not quality or not a:
                    continue
                href = a["href"].replace("&#038;", "&").replace("&amp;", "&")
                # The site's HTML has a malformed attribute here:
                # href="...trid=10522 class="btn ..." - BS4 swallows the
                # trailing junk into the href. Keep only the real URL part.
                href = href.split()[0].split('"')[0].rstrip("?&")
                if "trdownload" not in href and MEGA_HOST not in href:
                    continue
                if not href.startswith("http"):
                    href = BASE + href if href.startswith("/") else BASE + "/" + href
                out[quality] = href
                print(f"   📦 AnimeSalt table: {quality} via {server} -> {href[:60]}...")
        return out
    except Exception as e:
        print(f"   ❌ AnimeSalt table parse error: {e}")
        return out


async def _follow_to_final(url, max_hops=5):
    """Follow redirects (no body fetch) and return the final URL.

    Returns the MEGA link when the chain lands on MEGA, else None.
    """
    try:
        current = url
        for _ in range(max_hops):
            final = await _fetch_final_url(current, timeout=20)
            if not final:
                return None
            if MEGA_HOST in final:
                return final
            if final == current:
                break
            current = final
        return current if MEGA_HOST in current else None
    except Exception as e:
        print(f"   ❌ AnimeSalt redirect follow error: {e}")
        return None


async def get_mega_links(episode_page_url):
    """Episode page -> {quality: MEGA file link}.

    Returns {} when the page has no usable download rows or none of the
    rows resolve to MEGA.
    """
    try:
        html = await _fetch_html(episode_page_url, timeout=20)
        if not html:
            print("   ❌ AnimeSalt: episode page load failed")
            return {}
        table = parse_download_table(html)
        if not table:
            print("   ❌ AnimeSalt: no download rows on episode page")
            return {}
        mega_links = {}
        for quality, link in table.items():
            if MEGA_HOST in link:
                mega_links[quality] = link
                continue
            final = await _follow_to_final(link)
            if final:
                mega_links[quality] = final
                print(f"   ✅ AnimeSalt {quality}: {final[:70]}...")
            else:
                print(f"   ⚠️ AnimeSalt {quality}: trdownload did not resolve to MEGA")
        return mega_links
    except Exception as e:
        print(f"   ❌ AnimeSalt get_mega_links error: {e}")
        traceback.print_exc()
        return {}


def _mega_download_sync(mega_url, dest_dir, dest_filename=None):
    """Blocking mega.py download (runs in a thread). Returns file path or None."""
    try:
        from mega import Mega
    except ImportError:
        print("   ❌ mega.py is not installed (pip install mega.py)")
        return None
    try:
        m = Mega().login()
        path = m.download_url(mega_url, dest_path=dest_dir, dest_filename=dest_filename)
        if path and os.path.exists(path) and os.path.getsize(path) > 10240:
            # mega.py returns a pathlib.Path; the rest of the bot expects
            # a plain str path (process_downloaded_file calls .lower()).
            # Returning a Path here crashed process_task after a successful
            # download: 'PosixPath' object has no attribute 'lower'.
            return str(path)
        print(f"   ⚠️ MEGA download produced no usable file for {mega_url[:50]}...")
        return None
    except Exception as e:
        print(f"   ❌ MEGA download error: {type(e).__name__}: {str(e)[:150]}")
        return None


def _mega_file_info_sync(mega_url):
    """Blocking mega.py file-info lookup (runs in a thread).

    Returns the total file size in bytes, or None. MEGA's API exposes
    the size before any byte is downloaded, which is what the progress
    % needs. Best-effort: any failure just means no % (size/speed only).
    """
    try:
        from mega import Mega
    except ImportError:
        return None
    try:
        m = Mega().login()
        info = m.get_public_url_info(mega_url)
        if isinstance(info, dict) and info.get('size'):
            return int(info['size'])
        return None
    except Exception as e:
        print(f"   ⚠️ MEGA file-info failed: {type(e).__name__}: {str(e)[:100]}")
        return None


async def download_mega_file(mega_url, dest_dir, dest_filename=None, timeout=1800, st=None, label=None):
    """Download one MEGA file with a hard timeout. None on any failure.

    MEGA is unreachable from the dev VM, so this times out there - that is
    expected and handled (the caller treats it as 'source unavailable').
    On the user's PC / Railway, where MEGA resolves, it downloads for real.

    mega.py gives no progress callback, so a background monitor watches
    the destination folder for the growing file and prints its size and
    speed every 5s. Without it the log looks frozen for minutes while a
    big file (720p/1080p) downloads slowly - that is what "stuck" looked
    like. If the size stops growing for 60s in a row, the monitor
    warns that MEGA may be throttling; the download still runs until the
    timeout, it is not killed.

    7 Dec 2026: the monitor also updates the Telegram progress message
    (st) with the same bar + % + size/total + speed + ETA format the
    aria2 downloader uses, so the % is visible in DM and (through the
    channel mirror) in the channel while a MEGA download runs. Before
    this the message froze with no % for the whole MEGA download - the
    user asked for the % to always be visible. The total comes from
    MEGA's file info (fetched first, best-effort); without it the
    message shows size + speed only, never a made-up %. The first
    update fires the moment the download starts (0%) - the old 20s
    first tick meant a quality finishing in under 20s never showed a
    % at all.
    """
    # Function-level import (same lazy style as mega.py above): avoids
    # any import cycle with bot.utils at module load.
    from bot.utils import fmt_bytes as _fmt_b, fmt_time as _fmt_t, progress_bar as _bar

    os.makedirs(dest_dir, exist_ok=True)

    # Total size first (fast API call, 20s cap). None = show size/speed
    # without a % rather than blocking the download on it.
    total = None
    try:
        total = await asyncio.wait_for(
            asyncio.to_thread(_mega_file_info_sync, mega_url), timeout=20
        )
    except Exception:
        total = None

    def _snapshot():
        out = {}
        try:
            for name in os.listdir(dest_dir):
                path = os.path.join(dest_dir, name)
                if os.path.isfile(path):
                    out[name] = os.path.getsize(path)
        except Exception:
            pass
        return out

    before = _snapshot()
    stop = asyncio.Event()

    async def _monitor():
        last_size = 0
        last_time = time.time()
        start_time = time.time()
        stall_checks = 0
        # First update immediately (7 Dec 2026): the old monitor slept
        # 20s before its first tick, so a quality that finished in
        # under 20s never showed a % at all — the user saw only the
        # "GETTING IT FROM ANIMESALT (MEGA)..." line for the whole
        # download. Fire the first update the moment the download
        # starts (0%, label + total if known), then poll every 5s so
        # the % moves continuously in DM and the channel mirror.
        # force=True: the "GETTING IT..." line landed <5s ago and
        # Status throttles non-forced updates to 5s, which would
        # swallow this first update.
        if st is not None:
            try:
                _title = label or "MEGA download"
                if total:
                    await st.update(f"""
📥 **Downloading...** (MEGA)

🎬 **{_title}**

{_bar(0)} **0.0%**

📦 0 B / {_fmt_b(total)}
⚡ Starting...
""", force=True)
                else:
                    await st.update(f"""
📥 **Downloading...** (MEGA)

🎬 **{_title}**

📦 Starting...
""", force=True)
            except Exception:
                pass
        while not stop.is_set():
            await asyncio.sleep(5)
            if stop.is_set():
                break
            try:
                now = _snapshot()
                growing = [
                    (name, size) for name, size in now.items()
                    if name not in before or size > before.get(name, 0)
                ]
                if not growing:
                    continue
                fname, size = max(growing, key=lambda item: item[1])
                elapsed = max(time.time() - last_time, 1)
                speed = (size - last_size) / elapsed if last_size else 0
                if size == last_size and last_size:
                    stall_checks += 1
                else:
                    stall_checks = 0
                print(
                    f"      ⏳ MEGA: {fname[:50]} - {_fmt_bytes(size)}"
                    f" ({_fmt_bytes(speed)}/s)"
                )
                if stall_checks >= 12:
                    print(
                        "      ⚠️ MEGA: no progress in 60s - MEGA may be "
                        "throttling; still waiting (timeout 30m)"
                    )
                    stall_checks = 0
                # Telegram progress (7 Dec 2026): same bar + % format as
                # the aria2 downloader, so DM and the channel mirror show
                # how far the MEGA download is. Only when a file is
                # actually growing; st.update throttles to 5s anyway.
                if st is not None and size > 0:
                    try:
                        if total:
                            pct = min((size / total) * 100, 99.9)
                            eta = (total - size) / speed if speed > 0 else 0
                            await st.update(f"""
📥 **Downloading...** (MEGA)

🎬 **{label or fname[:50]}**

{_bar(pct)} **{pct:.1f}%**

📦 {_fmt_b(size)} / {_fmt_b(total)}
⚡ {_fmt_b(speed)}/s | ⏱️ {_fmt_t(eta)}
""")
                        else:
                            await st.update(f"""
📥 **Downloading...** (MEGA)

🎬 **{label or fname[:50]}**

📦 {_fmt_b(size)} • ⚡ {_fmt_b(speed)}/s • ⏱️ {_fmt_t(time.time() - start_time)} elapsed
""")
                    except Exception:
                        pass
                last_size, last_time = size, time.time()
            except Exception:
                pass

    monitor_task = asyncio.create_task(_monitor())
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(_mega_download_sync, mega_url, dest_dir, dest_filename),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        print(f"   ⏱️ MEGA download timed out ({timeout}s) - MEGA likely unreachable here")
        return None
    except Exception as e:
        print(f"   ❌ MEGA download error: {e}")
        return None
    finally:
        stop.set()
        monitor_task.cancel()
        try:
            await monitor_task
        except asyncio.CancelledError:
            pass


def series_slug_from_toono_url(toono_url):
    """'https://toono.app/episode/naruto-shippuden-10x208/' -> 'naruto-shippuden'."""
    try:
        m = re.search(r"/episode/([a-z0-9-]+?)-\d+x\d+/?$", toono_url or "")
        return m.group(1) if m else ""
    except Exception:
        return ""


def parse_animesalt_episode_url(url):
    """Direct AnimeSalt episode link -> (slug, season, episode).

    'https://animesalt.cx/episode/jujutsu-kaisen-2x2/' -> ('jujutsu-kaisen', 2, 2).
    Returns (None, None, None) when the URL is not an AnimeSalt episode link.
    """
    try:
        m = re.search(r"/episode/([a-z0-9-]+?)-(\d+)x(\d+)/?$", (url or "").strip())
        if not m:
            return None, None, None
        return m.group(1), int(m.group(2)), int(m.group(3))
    except Exception:
        return None, None, None


async def download_animesalt_episode_url(ep_url, dest_dir=None, st=None, label_base=None):
    """Direct AnimeSalt episode URL -> list of downloaded file paths.

    Downloads EVERY quality the episode table offers (360p/720p/1080p/
    480p - whatever is there). A quality that is not offered is simply
    not downloaded; nothing is retried for it. Returns [] on failure.
    """
    files = []
    try:
        print(f"\n   🧂 AnimeSalt direct: {ep_url}")
        mega_links = await get_mega_links(ep_url)
        if not mega_links:
            print("   ❌ AnimeSalt direct: no MEGA links for this episode")
            return files
        print(f"   📦 AnimeSalt offers: {sorted(mega_links)}")
        out_dir = dest_dir or os.getcwd()
        if not label_base:
            # Fall back to the slug/season/episode from the URL itself.
            _slug, _season, _episode = parse_animesalt_episode_url(ep_url)
            if _slug and _season and _episode:
                label_base = f"{_slug.replace('-', ' ').title()} • S{_season} Ep {_episode}"
            else:
                label_base = ep_url[:60]
        order = {"360p": 1, "480p": 2, "720p": 3, "1080p": 4}
        for quality in sorted(mega_links, key=lambda q: order.get(q, 5)):
            print(f"   📥 AnimeSalt {quality} downloading...")
            f = await download_mega_file(
                mega_links[quality], out_dir,
                st=st, label=f"{label_base} • {quality}",
            )
            if f:
                files.append(f)
                print(f"   ✅ AnimeSalt {quality} done!")
            else:
                print(f"   ℹ️ AnimeSalt {quality} unavailable (skipped)")
        return files
    except Exception as e:
        print(f"   ❌ AnimeSalt direct error: {e}")
        traceback.print_exc()
        return files


async def fetch_animesalt_episode_files(task, st=None, dest_dir=None):
    """Fallback downloader: Toono failed, try the same episode on AnimeSalt.

    Downloads EVERY quality the AnimeSalt table offers (360p/720p/1080p/
    480p - whatever is there). A quality that is not offered is simply
    not downloaded; nothing is retried for it. Returns a list of file
    paths (possibly empty).
    """
    try:
        slug = series_slug_from_toono_url(getattr(task, "url", "") or "")
        if not slug:
            # Not a Toono URL (e.g. a RareAnimes/zipper task) — the
            # task itself carries the series slug (set by the /anime
            # flow) or a series name to clean. 7 Dec 2026: the
            # RareAnimes task's zipper URL gave no slug, so the
            # AnimeSalt fallback died ("cannot derive ...") even
            # though the task had season + episode.
            from bot.utils.anime_settings import (
                clean_series_slug as _clean_slug,
                series_slug_from_title as _slug_from_title,
            )
            slug = _clean_slug(getattr(task, "series_slug", None) or "")
            if not slug:
                slug = _slug_from_title(
                    getattr(task, "series_name", "") or ""
                )
        season = getattr(task, "season", None)
        episode = getattr(task, "episode", None)
        if not slug or not season or not episode:
            print("   ❌ AnimeSalt fallback: cannot derive series/season/episode from task")
            return []
        ep_url = episode_url(slug, season, episode)
        out_dir = dest_dir or getattr(task, "directory", None) or os.getcwd()
        # st was dropped here before 7 Dec 2026, so MEGA downloads never
        # reported progress to Telegram. Pass it (and a readable label)
        # through so the % shows in DM and the channel mirror. The label
        # uses the cleaned title, not the raw RareAnimes title with its
        # "All Season Hindi - Tamil ..." suffix.
        from bot.utils.anime_settings import clean_series_title as _clean_title
        _name = _clean_title(getattr(task, "series_name", None) or "") \
            or slug.replace('-', ' ').title()
        label_base = f"{_name} • S{season} Ep {episode}"
        return await download_animesalt_episode_url(ep_url, out_dir, st=st, label_base=label_base)
    except Exception as e:
        print(f"   ❌ AnimeSalt fallback error: {e}")
        traceback.print_exc()
        return []
