
import asyncio
import os
import re
import time
import traceback
import urllib.parse

import aiohttp
from bs4 import BeautifulSoup

from bot.config import PROGRESS_UPDATE_INTERVAL
from bot.utils import clean_unwanted_tags, fmt_bytes, fmt_time, progress_bar
from bot.utils.font import font

from .http import fetch_page





class AnimeDubHindiDirectDownloader:

    def __init__(self, task, st=None):
        self.task = task
        self.st = st
        self.dir = task.directory
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }

    def get_real_filename(self, response, url):
        try:

            if "content-disposition" in response.headers:
                cd = response.headers["content-disposition"]
                fname = re.findall(r"filename\*?=([^;]+)", cd, re.IGNORECASE)
                if fname:
                    clean_name = fname[0].strip().strip('"').strip("'")
                    if "UTF-8''" in clean_name:
                        clean_name = clean_name.split("UTF-8''")[-1]
                    return urllib.parse.unquote(clean_name)


            if url:
                name = urllib.parse.unquote(url.split("/")[-1].split("?")[0])
                if name and len(name) > 3:
                    return name
        except Exception:
            pass

        return f"video_{int(time.time())}.mkv"

    def _cloud_download_target(self, soup, base_url):
        for el in soup.find_all(["a", "button"]):
            text = el.get_text(strip=True).lower()
            classes = " ".join(el.get("class", [])).lower()
            if "cloud" not in text and "cloud" not in classes:
                continue
            href = el.get("href", "")
            if href and "javascript" not in href.lower():
                return urllib.parse.urljoin(base_url, href)
            onclick = el.get("onclick", "")
            m = re.search(r"(https?://[^\s\"'()]+)", onclick)
            if m:
                return m.group(1)
        return None

    @staticmethod
    def _find_download_link(soup, html):
        anchors = soup.find_all("a", href=True)

        def _valid(href):
            if not href or "javascript" in href.lower():
                return False
            if "links.animedubhindi" in href or "re.php" in href:
                return False
            return href.startswith("http")


        for needle in ("download file", "download"):
            for a in anchors:
                text = a.get_text(strip=True).lower()
                href = a.get("href", "")
                if needle in text and _valid(href):
                    return href

        for needle in (".mkv", ".mp4", "download"):
            for a in anchors:
                href = a.get("href", "")
                if needle in href.lower() and _valid(href):
                    return href

        for a in anchors:
            classes = " ".join(a.get("class", [])).lower()
            href = a.get("href", "")
            if "download" in classes and _valid(href):
                return href

        for b in soup.find_all("button"):
            if "download" in b.get_text(strip=True).lower():
                parent = b.find_parent("a", href=True)
                if parent and _valid(parent.get("href", "")):
                    return parent["href"]

        for pattern in (
            r"(https?://[^\s<>\"']+\.mkv[^\s<>\"']*)",
            r"(https?://[^\s<>\"']+\.mp4[^\s<>\"']*)",
            r"(https?://[^\s<>\"']+/download[^\s<>\"']*)",
        ):
            for match in re.findall(pattern, html):
                if "links.animedubhindi" not in match:
                    return match
        return None

    async def get_final_link_from_multi(self, multi_url):
        try:

            if not multi_url.startswith("http"):
                if multi_url.startswith("/"):
                    multi_url = "https://links.animedubhindi.me" + multi_url
                else:
                    multi_url = "https://links.animedubhindi.me/" + multi_url
                print(f"   🔗 Fixed relative URL: {multi_url[:60]}...")

            if self.st:
                await self.st.update(font("🔍 **Finding direct download link...**"))

            print(f"   🌐 Opening Multi page: {multi_url[:60]}...")

            html, final_url = await fetch_page(multi_url, headers=self.headers, timeout=60)
            if not html:
                return None

            soup = BeautifulSoup(html, "html.parser")


            cloud_target = self._cloud_download_target(soup, final_url)
            if cloud_target:
                print("   ✅ Following Cloud Download target...")
                html2, final_url2 = await fetch_page(cloud_target, headers=self.headers, timeout=60)
                if html2:
                    html, final_url = html2, final_url2
                    soup = BeautifulSoup(html, "html.parser")


            final_link = self._find_download_link(soup, html)
            if final_link:
                print(f"   ✅ Found download link: {final_link[:60]}...")
            return final_link

        except Exception as e:
            print(f"   ❌ Get final link error: {e}")
            traceback.print_exc()
            return None

    async def download_file(self, url, quality="720P"):
        try:
            if self.st:
                await self.st.update(font(f"📥 **Direct Download Starting...**\n\n⚡ Quality: {quality}\n⏳ Connecting..."))

            print(f"   📥 Downloading: {url[:60]}...")

            async with aiohttp.ClientSession(headers=self.headers) as session:
                async with session.get(url, timeout=120) as response:
                    response.raise_for_status()


                    filename = f"video_{int(time.time())}.mkv"
                    if "content-disposition" in response.headers:
                        cd = response.headers["content-disposition"]
                        fname = re.findall(r"filename\*?=([^;]+)", cd, re.IGNORECASE)
                        if fname:
                            clean_name = fname[0].strip().strip('"').strip("'")
                            if "UTF-8''" in clean_name:
                                clean_name = clean_name.split("UTF-8''")[-1]
                            filename = urllib.parse.unquote(clean_name)

                    filename = clean_unwanted_tags(filename, self.task.user_id)
                    if not filename.endswith((".mkv", ".mp4", ".avi", ".webm")):
                        filename += ".mkv"

                    save_path = os.path.join(self.dir, filename)
                    total_size = int(response.headers.get("content-length", 0))

                    if 0 < total_size < 10 * 1024 * 1024:
                        return None

                    downloaded = 0
                    start_time = time.time()
                    last_update = start_time

                    with open(save_path, "wb") as f:
                        async for chunk in response.content.iter_chunked(8192):
                            f.write(chunk)
                            downloaded += len(chunk)


                            await asyncio.sleep(0)

                            now = time.time()
                            if now - last_update >= PROGRESS_UPDATE_INTERVAL and self.st:
                                elapsed = now - start_time
                                speed = downloaded / elapsed if elapsed > 0 else 0
                                pct = (downloaded / total_size * 100) if total_size > 0 else 0
                                eta = (total_size - downloaded) / speed if speed > 0 else 0

                                bar = progress_bar(pct)
                                await self.st.update(font(f"""
📥 **Direct Downloading...**

🎬 **{self.task.series_name}**
📔 **Episode:** {self.task.episode or 'N/A'}
🎥 **Quality:** {quality}

{bar} **{pct:.1f}%**

📦 {fmt_bytes(downloaded)} / {fmt_bytes(total_size) if total_size > 0 else '???'}
⚡ {fmt_bytes(speed)}/s | ⏱️ {fmt_time(eta)}

🚀 Method: Direct (Primary)
"""))
                                last_update = now

            actual_size = os.path.getsize(save_path)
            if actual_size < 10 * 1024 * 1024:
                try:
                    os.remove(save_path)
                except Exception:
                    pass
                return None

            return save_path

        except Exception as e:
            print(f"   ❌ Direct download error: {e}")
            return None

    async def download_from_multi(self, multi_url, quality="720P"):
        try:
            print("\n   🚀 PRIMARY METHOD: Direct Download")
            print(f"   🔗 Multi URL: {multi_url[:60]}...")


            final_url = await self.get_final_link_from_multi(multi_url)

            if not final_url:
                print("   ❌ Direct method failed - No final link found")
                return None


            result = await self.download_file(final_url, quality)

            return result

        except Exception as e:
            print(f"   ❌ Direct download error: {e}")
            return None
