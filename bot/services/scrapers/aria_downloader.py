
import asyncio
import os
import re
import time
import traceback
import urllib.parse

import aiohttp
from bs4 import BeautifulSoup

from bot.config import ARIA2C_BIN, PROGRESS_UPDATE_INTERVAL
from bot.utils import (
    clean_anime_name,
    clean_unwanted_tags,
    fmt_bytes,
    fmt_time,
    progress_bar,
)
from bot.utils.font import font

from .cookies import jar_to_dicts, save_cookies_netscape
from .http import BROWSER_UA, fetch_html, scan_quality_links


def _is_juicy_link(link, referer):
    try:
        host = (urllib.parse.urlparse(link).hostname or "").lower()
        ref = (referer or "").lower()
        return "groovy.monster" in host or "argon" in ref or "razorshell" in ref
    except Exception:
        return False


def _stored_qualities_for_task(task):
    """Qualities already posted in the task's channel for this episode.

    Exact per-quality file-store lookups (lookup_file_entry_exact —
    the plain lookup falls back to other qualities, which would be
    wrong here). Only the task's own channel counts: the same episode
    in another user's channel does not skip anything. Returns a set
    like {"360p", "720p"} (lowercase).
    """
    try:
        from bot.utils.file_store import lookup_file_entry_exact
        from bot.utils.anime_settings import normalize_slug
        slug = getattr(task, "series_slug", None)
        if not slug:
            name = (getattr(task, "series_name", "") or "").strip()
            slug = normalize_slug(name) if name else ""
        season = getattr(task, "season", None)
        episode = getattr(task, "episode", None)
        channel_id = getattr(task, "anime_channel_id", None)
        if not slug or not season or not episode or not channel_id:
            return set()
        found = set()
        for q in ("360p", "480p", "720p", "1080p", "2160p"):
            entry = lookup_file_entry_exact(slug, season, episode, q)
            if entry and entry.get("channel_id") and int(entry["channel_id"]) == int(channel_id):
                found.add(q)
        return found
    except Exception as e:
        print(f"   ⚠️ Stored-quality check failed: {e}")
        return set()


def _fetch_site(url, referer):
    def _reg_domain(host):
        parts = (host or "").lower().split(".")
        return ".".join(parts[-2:]) if len(parts) >= 2 else (host or "")
    try:
        u_host = urllib.parse.urlparse(url).hostname or ""
        r_host = urllib.parse.urlparse(referer or "").hostname or ""
    except Exception:
        return "cross-site"
    if not u_host or not r_host:
        return "cross-site"
    return "same-site" if _reg_domain(u_host) == _reg_domain(r_host) else "cross-site"


def _browser_headers(url, referer, user_agent):
    return {
        "User-Agent": user_agent,
        "Referer": referer,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": _fetch_site(url, referer),
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
    }


def _download_progress_text(task, quality, downloaded, total_bytes, start, url, num=None, total_q=None):
    """aria2-style download progress text for the curl_cffi / HTTP paths.

    Same layout as the aria2 update (bar + % + size/total + speed +
    ETA, series/season/episode/quality lines, cancel line) so DM and
    the channel mirror show the same thing whichever downloader runs.
    When the total is unknown (no Content-Length) there is no bar and
    no % — only size, speed and elapsed. A % is never faked.
    """
    elapsed = max(time.time() - start, 0.001)
    speed = downloaded / elapsed
    source_url = getattr(task, "swift_url", None) or url or ""
    url_display = source_url[:42] + "..." if len(source_url) > 45 else (source_url or "—")
    clean_series = clean_anime_name(task.series_name)
    if not clean_series or clean_series in ["Unknown", ""]:
        clean_series = task.series_name
    ep_display = task.episode or "N/A"
    season_display = getattr(task, "season", None) or "N/A"
    batch_line = ""
    if getattr(task, "batch_mode", False):
        batch_line = f"\n📑 Batch: Ep {task.current_episode}/{task.total_episodes}"
    count_line = ""
    if num and total_q:
        count_line = f"\n\n📊 Downloading {num}/{total_q} qualities"
    if total_bytes:
        pct = min((downloaded / total_bytes) * 100, 100)
        eta = (total_bytes - downloaded) / speed if speed > 0 else 0
        bar = progress_bar(pct)
        mid = (f"{bar} **{pct:.1f}%**\n\n"
               f"📦 {fmt_bytes(downloaded)} / {fmt_bytes(total_bytes)}\n"
               f"⚡ {fmt_bytes(speed)}/s | ⏱️ {fmt_time(eta)}")
    else:
        mid = (f"📦 {fmt_bytes(downloaded)}\n"
               f"⚡ {fmt_bytes(speed)}/s • ⏱️ {fmt_time(elapsed)} elapsed")
    return f"""
📥 **Downloading...**
🔗 `{url_display}`

🎬 **{clean_series}**
🏝️ Season: {season_display}
📔 Episode: {ep_display}
🎥 Quality: {quality.upper()}
🎙️ Language: Detecting...

{mid}{count_line}{batch_line}

❌ Cancel: `/cancel {task.cancel_id}`
"""





class Downloader:
    def __init__(self, task, st=None):
        self.task = task
        self.st = st
        self.dir = task.directory

    def save_cookies_netscape(self, cookies, path):
        save_cookies_netscape(cookies, path)

    async def _report_progress(self, url, quality, downloaded, total_bytes, start, num=None, total_q=None, force=False):
        """One download progress update (DM + channel mirror via st).

        Status.update throttles to PROGRESS_UPDATE_INTERVAL (5s); the
        first update of a download is forced so it replaces the stale
        "Extracting link..." text the moment the download starts
        (7 Dec 2026: that text stayed up for the whole Toono/Juicy
        download because the curl_cffi path never reported anything).
        """
        if not self.st:
            return
        text = _download_progress_text(
            self.task, quality, downloaded, total_bytes, start, url, num, total_q
        )
        await self.st.update(font(text), force=force)

    async def download_with_aria2(self, url, cookie_file, referer, user_agent, quality, num, total):
        start_time = time.time()
        max_download_time = 1800
        est = {"1080p": 220, "720p": 90, "480p": 55, "360p": 40}.get(quality, 100) * 1024 * 1024

        fetch_site = _fetch_site(url, referer)
        cmd = [
            ARIA2C_BIN,
            "-x", "16", "-s", "16", "-k", "2M",
            "--min-split-size=2M",
            "-d", self.dir,
            "--load-cookies", cookie_file,
            "--user-agent", user_agent,
            "--referer", referer,
            "--header", "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "--header", "Accept-Language: en-US,en;q=0.9",
            "--header", f"Sec-Fetch-Site: {fetch_site}",
            "--header", "Sec-Fetch-Mode: navigate",
            "--header", "Sec-Fetch-Dest: document",
            "--header", "Sec-Fetch-User: ?1",
            "--header", "Upgrade-Insecure-Requests: 1",
            "--check-certificate=false",
            "--console-log-level=warn",
            "--file-allocation=none",
            "--summary-interval=0",
            "--timeout=60",
            "--connect-timeout=30",
            "--max-tries=5",
            "--retry-wait=3",
            "--stream-piece-selector=geom",
            url
        ]

        before_files = set(os.listdir(self.dir)) if os.path.exists(self.dir) else set()

        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT
        )


        self.task.active_process = process

        last_size = 0
        last_time = time.time()
        last_progress_time = time.time()
        STUCK_TIMEOUT = 90

        while process.returncode is None:
            await asyncio.sleep(1)


            if self.task.cancelled:
                print("      ❌ CANCELLED by user!")
                try:
                    process.terminate()
                    await asyncio.sleep(1)
                    process.kill()
                except Exception:
                    pass
                self.task.active_process = None

                after_cancel = set(os.listdir(self.dir)) if os.path.exists(self.dir) else set()
                for f in after_cancel - before_files:
                    try:
                        os.remove(os.path.join(self.dir, f))
                    except Exception:
                        pass
                return None


            if time.time() - start_time > max_download_time:
                print(f"      ⏰ Download timeout for {quality}")
                try:
                    process.terminate()
                    await asyncio.sleep(1)
                    process.kill()
                except Exception:
                    pass
                return None

            current_file = None
            current_size = 0

            for f in os.listdir(self.dir):
                if f not in before_files and not f.endswith(".aria2") and f != "cookies.txt":
                    fp = os.path.join(self.dir, f)
                    if os.path.isfile(fp):
                        try:
                            sz = os.path.getsize(fp)
                            if sz > current_size:
                                current_size = sz
                                current_file = f
                        except Exception:
                            pass

            if current_file and current_size > 0:
                now = time.time()

                speed = (current_size - last_size) / max(1, now - last_time)

                if current_size > last_size:
                    last_progress_time = now
                last_size = current_size
                last_time = now


                if now - last_progress_time > STUCK_TIMEOUT:
                    print(f"      ⚠️ Download stuck ({STUCK_TIMEOUT}s no progress), killing...")
                    try:
                        process.terminate()
                        await asyncio.sleep(1)
                        process.kill()
                    except Exception:
                        pass
                    return None

                if current_size > est * 0.9:
                    est = int(current_size * 1.2)

                pct = min((current_size / est) * 100, 99)
                eta = (est - current_size) / speed if speed > 0 else 0

                bar = progress_bar(pct)

                if self.st:

                    source_url = self.task.swift_url or url
                    if len(source_url) > 45:
                        url_display = source_url[:42] + "..."
                    else:
                        url_display = source_url


                    clean_series = clean_anime_name(self.task.series_name)
                    if not clean_series or clean_series in ["Unknown", ""]:
                        clean_series = self.task.series_name


                    ep_display = self.task.episode or "N/A"
                    season_display = getattr(self.task, "season", None) or "N/A"


                    batch_line = ""
                    if self.task.batch_mode:
                        batch_line = f"\n📑 Batch: Ep {self.task.current_episode}/{self.task.total_episodes}"

                    await self.st.update(font(f"""
📥 **Downloading...**
🔗 `{url_display}`

🎬 **{clean_series}**
🏝️ Season: {season_display}
📔 Episode: {ep_display}
🎥 Quality: {quality.upper()}
🎙️ Language: Detecting...

{bar} **{pct:.1f}%**

📦 {fmt_bytes(current_size)} / {fmt_bytes(est)}
⚡ {fmt_bytes(speed)}/s | ⏱️ {fmt_time(eta)}

📊 Downloading {num}/{total} qualities{batch_line}

❌ Cancel: `/cancel {self.task.cancel_id}`
"""))

            try:
                await asyncio.wait_for(asyncio.shield(process.wait()), timeout=0.1)
            except asyncio.TimeoutError:
                pass


        self.task.active_process = None

        await process.wait()


        if process.returncode != 0:
            print(f"   ❌[Error] Download incomplete (Aria2c code: {process.returncode})")
            for f in os.listdir(self.dir):
                if f not in before_files and f != "cookies.txt":
                    try:
                        os.remove(os.path.join(self.dir, f))
                    except Exception:
                        pass
            return None

        after_files = set(os.listdir(self.dir))
        new_files = after_files - before_files


        incomplete_files = set()
        for f in os.listdir(self.dir):
            if f.endswith(".aria2"):
                incomplete_files.add(f[:-6])

        for f in list(new_files):
            if f.endswith(".aria2"):
                new_files.discard(f)
                try:
                    os.remove(os.path.join(self.dir, f))
                except Exception:
                    pass
            elif f in incomplete_files:

                new_files.discard(f)
                try:
                    os.remove(os.path.join(self.dir, f))
                except Exception:
                    pass

        if new_files:
            largest = None
            largest_size = 0

            for f in new_files:
                if f == "cookies.txt":
                    continue
                fp = os.path.join(self.dir, f)
                try:
                    sz = os.path.getsize(fp)
                    if sz > largest_size:
                        largest_size = sz
                        largest = fp
                except Exception:
                    pass

            if largest and largest_size > 1024:
                original_name = os.path.basename(largest)
                clean_name = clean_unwanted_tags(original_name)


                video_exts = [".mkv", ".avi", ".webm", ".mov", ".wmv", ".flv"]
                for ext in video_exts:
                    if clean_name.lower().endswith(ext):
                        clean_name = clean_name[:-len(ext)] + ".mp4"
                        break

                if not clean_name.lower().endswith(".mp4"):
                    clean_name = clean_name + ".mp4"

                clean_path = os.path.join(self.dir, clean_name)

                if original_name != clean_name:
                    try:
                        os.rename(largest, clean_path)
                        print(f"      📂 Original: {original_name}")
                        print(f"      ✨ Cleaned:  {clean_name}")
                        largest = clean_path
                    except Exception:
                        pass

                return largest

        return None

    async def download_with_http(self, url, referer, user_agent, quality, num=None, total=None):
        headers = _browser_headers(url, referer, user_agent)
        parsed = urllib.parse.urlparse(url)
        try:
            timeout = aiohttp.ClientTimeout(total=1800, connect=30, sock_read=120)
            async with aiohttp.ClientSession(headers=headers, timeout=timeout) as sess:
                async with sess.get(url, allow_redirects=True) as resp:
                    if resp.status != 200:
                        print(f"      ❌ HTTP download {resp.status}")
                        return None
                    fname = None
                    cd = resp.headers.get("Content-Disposition", "")
                    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", cd)
                    if m:
                        fname = urllib.parse.unquote(m.group(1).strip().strip('"'))
                    if not fname:
                        fname = os.path.basename(parsed.path) or f"download_{quality}.mp4"
                    fname = clean_unwanted_tags(fname)
                    if not fname.lower().endswith(".mp4"):
                        fname = fname + ".mp4"
                    out_path = os.path.join(self.dir, fname)
                    total_size = None
                    try:
                        total_size = int(resp.headers.get("Content-Length") or 0) or None
                    except (TypeError, ValueError):
                        total_size = None
                    downloaded = 0
                    start = time.time()
                    first = True
                    last_report = 0
                    with open(out_path, "wb") as fh:
                        async for chunk in resp.content.iter_chunked(1024 * 256):
                            if self.task.cancelled:
                                try:
                                    fh.close()
                                except Exception:
                                    pass
                                try:
                                    os.remove(out_path)
                                except Exception:
                                    pass
                                return None
                            if chunk:
                                fh.write(chunk)
                                downloaded += len(chunk)
                                # Progress (7 Dec 2026): this path used
                                # to download in silence like curl_cffi.
                                # Report ~1/s; Status.update throttles
                                # the actual Telegram edits to 5s.
                                if self.st and time.time() - last_report >= 1:
                                    last_report = time.time()
                                    await self._report_progress(
                                        url, quality, downloaded, total_size,
                                        start, num, total, force=first,
                                    )
                                    first = False
                    if downloaded > 1024 and os.path.exists(out_path):
                        print(f"      ✅ HTTP download done: {fmt_bytes(downloaded)}")
                        return out_path
                    try:
                        os.remove(out_path)
                    except Exception:
                        pass
                    return None
        except Exception as e:
            print(f"      ❌ HTTP download error: {e}")
            return None

    def _curl_cffi_sync(self, url, referer, user_agent, quality, prog=None):
        try:
            from curl_cffi import requests as crequests
        except Exception as e:
            print(f"      ❌ curl_cffi not installed: {e}")
            return None
        headers = _browser_headers(url, referer, user_agent)
        parsed = urllib.parse.urlparse(url)
        try:
            r = crequests.get(url, headers=headers, impersonate="chrome",
                              timeout=120, stream=True, allow_redirects=True)
            if r.status_code != 200:
                print(f"      ❌ curl_cffi download {r.status_code}")
                return None
            fname = None
            cd = r.headers.get("Content-Disposition", "")
            m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)\"?", cd)
            if m:
                fname = urllib.parse.unquote(m.group(1).strip().strip('"'))
            if not fname:
                fname = os.path.basename(parsed.path) or f"download_{quality}.mp4"
            fname = clean_unwanted_tags(fname)
            if not fname.lower().endswith(".mp4"):
                fname = fname + ".mp4"
            out_path = os.path.join(self.dir, fname)
            # Total for the progress % (Content-Length when the server
            # sends one; None means "unknown — never fake a %").
            # prog is a dict shared with the async poller: this sync
            # worker runs in a thread and cannot await st.update.
            if prog is not None:
                try:
                    prog["total"] = int(r.headers.get("Content-Length") or 0) or None
                except (TypeError, ValueError):
                    prog["total"] = None
            downloaded = 0
            with open(out_path, "wb") as fh:
                for chunk in r.iter_content(1024 * 256):
                    if self.task.cancelled:
                        try:
                            fh.close()
                        except Exception:
                            pass
                        try:
                            os.remove(out_path)
                        except Exception:
                            pass
                        return None
                    if chunk:
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if prog is not None:
                            prog["downloaded"] = downloaded
            if downloaded > 1024 and os.path.exists(out_path):
                print(f"      ✅ curl_cffi download done: {fmt_bytes(downloaded)}")
                return out_path
            try:
                os.remove(out_path)
            except Exception:
                pass
            return None
        except Exception as e:
            print(f"      ❌ curl_cffi download error: {e}")
            return None

    async def download_with_curl_cffi(self, url, referer, user_agent, quality, num=None, total=None):
        os.makedirs(self.dir, exist_ok=True)
        # Progress (7 Dec 2026): this path used to download in silence
        # and only print "curl_cffi download done" at the end, so the
        # status stayed on "Extracting link..." for the whole Toono /
        # Juicy download. The sync worker records bytes into prog and
        # this loop polls it (~1/s) and reports the same aria2-style
        # progress; Status.update throttles the edits to 5s.
        prog = {"total": None, "downloaded": 0, "start": time.time()}
        worker = asyncio.create_task(
            asyncio.to_thread(self._curl_cffi_sync, url, referer, user_agent, quality, prog)
        )
        first = True
        while not worker.done():
            await asyncio.sleep(1)
            if self.st and (prog["downloaded"] > 0 or prog["total"]):
                await self._report_progress(
                    url, quality, prog["downloaded"], prog["total"],
                    prog["start"], num, total, force=first,
                )
                first = False
        return await worker

    async def download(self, swift):
        files = []
        downloaded_qualities = set()
        # Qualities the source ACTUALLY offers (seen in scan/Juicy/Selenium).
        # A quality the source never offers is never expected, never
        # retried and never warned about (480p does not exist on Toono).
        offered_qualities = set()
        # Every quality the source page lists, stored or not — the
        # top-up path uses it to tell "page offers only qualities we
        # already have" apart from "page could not be read".
        page_offered = set()
        # Top-up tasks (6 Dec 2026): the episode is already partly in
        # its channel — only fetch qualities NOT in the file-store yet.
        # Seeding downloaded_qualities makes every scan (HTTP, Juicy,
        # Selenium) skip stored qualities, and the "all done" check
        # treat them as done. Non-top-up tasks never consult the store
        # here — their process_task short-circuit already handled
        # cached episodes.
        if getattr(self.task, "topup", False):
            stored_qualities = _stored_qualities_for_task(self.task)
            if stored_qualities:
                print(f"   🗄️ Top-up: already in channel: {sorted(stored_qualities)} — skipping")
                downloaded_qualities.update(stored_qualities)


        original_swift_url = swift

        print(f"[{self.task.task_id}] Target: {swift}")

        try:
            if self.st:
                await self.st.update(font("🔍 **Finding download links...**"))

            max_quality_retries = 3
            cookie_file = None
            selenium_tried = False
            juicy_tried = False
            link_referer = {}

            for quality_attempt in range(max_quality_retries):
                print(f"\n   🔄 Scan attempt {quality_attempt + 1}/{max_quality_retries}")

                cookie_file = os.path.join(self.dir, "cookies.txt")
                found_links = []

                try:

                    print(f"   🌐 Opening: {original_swift_url[:60]}...")
                    user_agent = BROWSER_UA

                    timeout_obj = aiohttp.ClientTimeout(total=60)
                    connector = aiohttp.TCPConnector(ssl=False)
                    async with aiohttp.ClientSession(
                        headers={"User-Agent": user_agent},
                        timeout=timeout_obj,
                        connector=connector,
                    ) as session:
                        async with session.get(original_swift_url, allow_redirects=True) as resp:
                            if resp.status != 200:
                                print(f"   ⚠️ HTTP {resp.status} for Swift page")
                                await asyncio.sleep(3)
                                continue
                            current_url = str(resp.url)
                            html = await resp.text()


                        if "rareanimes" in current_url or "raretoonsindia" in current_url:
                            print("   ⚠️ Wrong redirect!")
                            await asyncio.sleep(3)
                            continue

                        print(f"   📍 Page at: {current_url[:60]}...")


                        save_cookies_netscape(
                            jar_to_dicts(session.cookie_jar, current_url),
                            cookie_file,
                        )




                        soup = BeautifulSoup(html, "html.parser")
                        scan_quality_links(
                            soup, found_links, downloaded_qualities,
                            allow_fhd=True, skip_rare=True, tag="✅",
                            seen=page_offered,
                        )




                        try:
                            iframes = soup.find_all("iframe", src=True)
                            for iframe in iframes:
                                try:
                                    iframe_url = urllib.parse.urljoin(
                                        original_swift_url, iframe["src"]
                                    )
                                    iframe_html = await fetch_html(
                                        iframe_url,
                                        headers={"User-Agent": user_agent},
                                        timeout=20,
                                    )
                                    if iframe_html:
                                        iframe_soup = BeautifulSoup(iframe_html, "html.parser")
                                        scan_quality_links(
                                            iframe_soup, found_links, downloaded_qualities,
                                            allow_fhd=False, skip_rare=False, tag="[Iframe] ✅",
                                            seen=page_offered,
                                        )
                                except Exception:
                                    pass
                        except Exception:
                            pass










                    if not found_links and not juicy_tried:
                        juicy_tried = True
                        print("   🧃 HTTP found nothing — trying Juicy API flow...")
                        try:
                            from bot.services.scrapers.juicy import (
                                juicy_get_quality_links,
                            )
                            ju_links, ju_player = await asyncio.wait_for(
                                juicy_get_quality_links(original_swift_url),
                                timeout=120,
                            )
                            if ju_links:
                                for q, u in ju_links:
                                    page_offered.add(q)
                                    if q not in downloaded_qualities and u not in [
                                        x[1] for x in found_links
                                    ]:
                                        found_links.append((q, u))
                                        if ju_player:
                                            link_referer[u] = ju_player
                        except Exception as e:
                            print(f"   ❌ Juicy flow error: {e}")












                    # Top-up tasks: the Swift page was read and lists
                    # only qualities already in the channel — a browser
                    # pass would find the same links, so skip Selenium.
                    _topup_only_stored = getattr(self.task, "topup", False) and bool(page_offered)
                    if not found_links and not selenium_tried and not _topup_only_stored:
                        selenium_tried = True
                        print("   🌐 HTTP found nothing — trying Selenium fallback...")
                        try:
                            from bot.services.selenium_fallback import (
                                selenium_get_quality_links,
                            )



                            se_links, se_cookies = await asyncio.wait_for(
                                selenium_get_quality_links(
                                    original_swift_url
                                ),
                                timeout=150,
                            )
                            if se_links:
                                for q, u in se_links:
                                    page_offered.add(q)
                                    if q not in downloaded_qualities and u not in [
                                        x[1] for x in found_links
                                    ]:
                                        found_links.append((q, u))
                                if se_cookies:
                                    save_cookies_netscape(se_cookies, cookie_file)
                        except Exception as e:
                            print(f"   ❌ Selenium fallback error: {e}")
                    elif not found_links and _topup_only_stored:
                        print("   ⏭️ Top-up: page lists only stored qualities — skipping Selenium")




                    if not found_links:
                        print("   ⚠️ No NEW qualities found")
                        if quality_attempt < max_quality_retries - 1:
                            await asyncio.sleep(3)
                        continue


                    unique = {}
                    for q, u in found_links:
                        if q not in unique:
                            unique[q] = u

                    found_links = [(q, u) for q, u in unique.items()]
                    offered_qualities.update(q for q, _u in found_links)
                    quality_order = {"360p": 1, "480p": 2, "720p": 3, "1080p": 4}
                    found_links.sort(key=lambda x: quality_order.get(x[0], 5))

                    print(f"   📊 New: {[x[0] for x in found_links]}")
                    print(f"   ✅ Done: {downloaded_qualities}")

                    self.task.swift_url = original_swift_url

                    for i, (quality, link) in enumerate(found_links, 1):

                        if quality in downloaded_qualities:
                            print(f"   ⏭️ Skip {quality} (already done)")
                            continue

                        print(f"\n   📥 {quality}...")

                        if _is_juicy_link(link, link_referer.get(link, original_swift_url)):
                            print(f"   🔄 {quality}: trying curl_cffi (Chrome TLS) first (Juicy link)...")
                            try:
                                f = await asyncio.wait_for(
                                    self.download_with_curl_cffi(
                                        link,
                                        link_referer.get(link, original_swift_url),
                                        user_agent,
                                        quality,
                                        i, len(found_links),
                                    ),
                                    timeout=1800,
                                )
                                if f and os.path.exists(f) and os.path.getsize(f) > 10240:
                                    files.append(f)
                                    downloaded_qualities.add(quality)
                                    print(f"   ✅ {quality} done (curl_cffi)!")
                                else:
                                    print(f"   ⚠️ {quality} curl_cffi download failed")
                            except Exception as e:
                                print(f"   ❌ {quality} curl_cffi error: {e}")

                        if quality not in downloaded_qualities:
                            for dl_attempt in range(3):
                                try:
                                    f = await self.download_with_aria2(
                                        link, cookie_file,
                                        link_referer.get(link, original_swift_url),
                                        user_agent,
                                        quality, i, len(found_links)
                                    )

                                    if f and os.path.exists(f) and os.path.getsize(f) > 10240:
                                        files.append(f)
                                        downloaded_qualities.add(quality)
                                        print(f"   ✅ {quality} done!")
                                        break
                                    else:
                                        print(f"   ⚠️ {quality} attempt {dl_attempt + 1} failed")
                                        if dl_attempt < 2:
                                            await asyncio.sleep(3)
                                except Exception as e:
                                    print(f"   ❌ {quality} error: {e}")

                        if quality not in downloaded_qualities:
                            print(f"   🔄 {quality}: trying browser-like HTTP download...")
                            try:
                                f = await self.download_with_http(
                                    link,
                                    link_referer.get(link, original_swift_url),
                                    user_agent,
                                    quality,
                                    i, len(found_links),
                                )
                                if f and os.path.exists(f) and os.path.getsize(f) > 10240:
                                    files.append(f)
                                    downloaded_qualities.add(quality)
                                    print(f"   ✅ {quality} done (HTTP)!")
                                else:
                                    print(f"   ⚠️ {quality} HTTP download failed")
                            except Exception as e:
                                print(f"   ❌ {quality} HTTP error: {e}")

                        if quality not in downloaded_qualities:
                            print(f"   🔄 {quality}: trying Brave browser download...")
                            try:
                                from .browser_download import browser_download_file
                                f = await asyncio.wait_for(
                                    browser_download_file(
                                        link_referer.get(link, original_swift_url),
                                        quality,
                                        self.dir,
                                    ),
                                    timeout=960,
                                )
                                if f and os.path.exists(f) and os.path.getsize(f) > 10240:
                                    files.append(f)
                                    downloaded_qualities.add(quality)
                                    print(f"   ✅ {quality} done (Browser)!")
                                else:
                                    print(f"   ⚠️ {quality} browser download failed")
                            except Exception as e:
                                print(f"   ❌ {quality} browser error: {e}")

                        await asyncio.sleep(2)


                    # Only expect qualities the source actually offered.
                    # (Old code hardcoded all four incl. 480p, so every
                    # episode re-scanned and warned for a quality that
                    # never exists on Toono.)
                    expected = set(offered_qualities)
                    missing = expected - downloaded_qualities

                    if not missing:
                        print("   ✅ ALL offered qualities done!")
                        break
                    elif quality_attempt < max_quality_retries - 1:
                        print(f"   ℹ️ Still missing (offered): {sorted(missing)} — retrying scan")
                    else:
                        # One info line per episode; the episode still
                        # succeeds with whatever downloaded.
                        print(f"   ℹ️ Unavailable this episode (skipped): {sorted(missing)}")

                except Exception as e:
                    print(f"   ❌ Attempt {quality_attempt + 1} error: {e}")
                    traceback.print_exc()


            if cookie_file and os.path.exists(cookie_file):
                try:
                    os.remove(cookie_file)
                except Exception:
                    pass

            # Top-up bookkeeping: if nothing was downloaded and the
            # source page only offers qualities that are already
            # stored, there is nothing new to fetch — the caller
            # treats this as a quiet no-op, not a failure.
            if getattr(self.task, "topup", False) and not files and page_offered and page_offered <= downloaded_qualities:
                self.task.topup_nothing_new = True
                print(f"   🗄️ Top-up: nothing new — page offers only {sorted(page_offered)}, all stored")

            self.task.files = files
            print(f"   🎉 Total: {len(files)} files, Done: {downloaded_qualities}")
            return files

        except Exception as e:
            print(f"[{self.task.task_id}] ❌ CRITICAL: {e}")
            traceback.print_exc()
            if getattr(self.task, "topup", False) and not files and page_offered and page_offered <= downloaded_qualities:
                self.task.topup_nothing_new = True
            return files
