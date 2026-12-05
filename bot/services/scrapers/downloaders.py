
import asyncio
import os
import time

import aiohttp

from bot.config import PROGRESS_UPDATE_INTERVAL
from bot.utils import clean_unwanted_tags, fmt_bytes, progress_bar
from bot.utils.font import font

from .direct import AnimeDubHindiDirectDownloader
from .resolvers import GDFlixResolver





class GDFlixDownloader:

    def __init__(self, task, st=None):
        self.task = task
        self.st = st
        self.dir = task.directory
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Referer": "https://gdflix.dev/",
        }

    async def download_file(self, url, filename, source_name="Direct"):
        save_path = os.path.join(self.dir, filename)

        try:
            async with aiohttp.ClientSession(headers=self.headers) as session:
                async with session.get(url, timeout=120) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length", 0))

                    if 0 < total < 30 * 1024 * 1024:
                        return None

                    downloaded = 0
                    last_update = time.time()

                    with open(save_path, "wb") as f:
                        async for chunk in resp.content.iter_chunked(8192):
                            f.write(chunk)
                            downloaded += len(chunk)


                            await asyncio.sleep(0)

                            now = time.time()
                            if now - last_update >= PROGRESS_UPDATE_INTERVAL and self.st:
                                pct = (downloaded / total * 100) if total > 0 else 0
                                bar = progress_bar(pct)
                                speed = downloaded / max(1, now - last_update)

                                await self.st.update(font(f"""
📥 **Downloading via {source_name}...**

🎬 **{self.task.series_name}**
📔 **Episode:** {self.task.episode or 'N/A'}

{bar} **{pct:.1f}%**

📦 {fmt_bytes(downloaded)} / {fmt_bytes(total)}
⚡ {fmt_bytes(speed)}/s
"""))
                                last_update = now

            actual_size = os.path.getsize(save_path)
            if actual_size < 30 * 1024 * 1024:
                os.remove(save_path)
                return None

            return save_path

        except Exception as e:
            print(f"      ❌ Download failed: {e}")
            if os.path.exists(save_path):
                try:
                    os.remove(save_path)
                except Exception:
                    pass
            return None

    async def download_from_gdflix(self, gdflix_url, quality="720P"):
        resolver = GDFlixResolver(self.st)


        soup = resolver.get_soup(gdflix_url)
        filename = f"video_{quality}.mkv"
        if soup and soup.title:
            title = soup.title.string.strip()
            title = title.replace("GDFlix |", "").replace("| GDFlix", "").strip()
            filename = clean_unwanted_tags(title, self.task.user_id)
            if not filename.endswith((".mkv", ".mp4")):
                filename += ".mkv"


        all_links = await resolver.extract_all_methods(gdflix_url)

        if not all_links:
            print("      ❌ No download links found!")
            return None


        categories = resolver.categorize_links(all_links)

        print(f"      📊 Links: Workers={len(categories['workers'])}, Google={len(categories['google'])}, R2={len(categories['r2'])}")


        priority_order = ["workers", "google", "r2", "aws", "other"]
        source_names = {
            "workers": "CFWorkers",
            "google": "GoogleDirect",
            "r2": "CloudflareR2",
            "aws": "AWS",
            "other": "Other",
        }

        for category in priority_order:
            for link in categories[category]:
                source = source_names.get(category, "Direct")
                print(f"      🔄 Trying {source}...")

                result = await self.download_file(link, filename, source)
                if result:
                    return result

                await asyncio.sleep(1)

        return None

    async def download_all_qualities(self, episode_data):
        files = []
        downloaded_qualities = set()

        multi_links = episode_data.get("multi_links", {})
        gdflix_links = episode_data.get("qualities", {})


        all_qualities = set(list(multi_links.keys()) + list(gdflix_links.keys()))

        if not all_qualities:
            print("   ❌ No download links found!")
            return files

        total = len(all_qualities)
        print(f"   📊 Downloading {total} quality(s)...")
        print(f"   📦 GDFlix links: {list(gdflix_links.keys())} (Primary - Quality Specific)")
        print(f"   🔗 Multi links: {list(multi_links.keys())} (Fallback - May not be quality specific)")


        quality_order = {"360P": 1, "480P": 2, "720P": 3, "1080P": 4}
        sorted_qualities = sorted(all_qualities, key=lambda x: quality_order.get(x, 5))

        for i, quality in enumerate(sorted_qualities, 1):
            if self.st:
                await self.st.update(font(f"""
📥 **Downloading Quality {i}/{total}**

🎬 **{self.task.series_name}**
📔 **Episode:** {self.task.episode}

⚡ **Quality:** {quality}

🔍 Finding best download method...
"""), force=True)

            print(f"\n   [{i}/{total}] {quality}")

            result = None
            quality_matched = False




            if quality in gdflix_links:
                print("   📦 Trying PRIMARY method (GDFlix - quality specific)...")

                try:
                    result = await self.download_from_gdflix(gdflix_links[quality], quality)

                    if result and os.path.exists(result):

                        filename_lower = os.path.basename(result).lower()
                        quality_num = quality.replace("P", "").replace("p", "")

                        if quality_num in filename_lower:
                            print(f"   ✅ PRIMARY method SUCCESS! Quality verified: {quality}")
                            files.append(result)
                            downloaded_qualities.add(quality)
                            await asyncio.sleep(2)
                            continue
                        else:
                            print(f"   ⚠️ Quality mismatch! Expected {quality}, got different")

                            files.append(result)
                            downloaded_qualities.add(quality)
                            await asyncio.sleep(2)
                            continue
                    else:
                        print("   ⚠️ PRIMARY method failed, trying fallback...")
                except Exception as e:
                    print(f"   ❌ PRIMARY method error: {e}")




            if quality in multi_links and quality not in downloaded_qualities:
                print("   🔗 Trying FALLBACK method (Multi/Direct)...")
                print("   ⚠️ WARNING: Multi links may not be quality-specific!")

                try:
                    direct_downloader = AnimeDubHindiDirectDownloader(self.task, self.st)
                    result = await direct_downloader.download_from_multi(multi_links[quality], quality)

                    if result and os.path.exists(result):
                        filename_lower = os.path.basename(result).lower()
                        quality_num = quality.replace("P", "").replace("p", "")


                        if quality_num in filename_lower:
                            print(f"   ✅ FALLBACK method SUCCESS! Quality verified: {quality}")
                            files.append(result)
                            downloaded_qualities.add(quality)
                        else:

                            actual_quality = None
                            for q in ["1080", "720", "480", "360"]:
                                if q in filename_lower:
                                    actual_quality = f"{q}P"
                                    break

                            if actual_quality and actual_quality not in downloaded_qualities:
                                print(f"   ⚠️ Got {actual_quality} instead of {quality}, keeping it")
                                files.append(result)
                                downloaded_qualities.add(actual_quality)
                            elif actual_quality and actual_quality in downloaded_qualities:
                                print(f"   ❌ Got {actual_quality} but already have it, deleting duplicate")
                                try:
                                    os.remove(result)
                                except Exception:
                                    pass
                            else:
                                print("   ⚠️ Unknown quality, keeping file anyway")
                                files.append(result)
                    else:
                        print("   ⚠️ FALLBACK method failed")
                except Exception as e:
                    print(f"   ❌ FALLBACK method error: {e}")

            if quality not in downloaded_qualities:
                print(f"   ❌ {quality} - ALL METHODS FAILED!")

            await asyncio.sleep(2)


        print("\n   📊 Download Summary:")
        print(f"   ✅ Successfully downloaded: {list(downloaded_qualities)}")
        missing = all_qualities - downloaded_qualities
        if missing:
            # One info line only: a quality the source lists but that did
            # not download is skipped, the episode still succeeds.
            print(f"   ℹ️ Unavailable this episode (skipped): {sorted(missing)}")

        self.task.files = files
        return files
