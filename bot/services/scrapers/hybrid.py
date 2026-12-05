
import base64
import re
import traceback
import urllib.parse

from bs4 import BeautifulSoup

from bot.utils.font import font

from .http import fetch_html, fetch_page, fetch_soup





class Resolver:
    def __init__(self, st=None):
        self.st = st
        self.h = {"User-Agent": "Mozilla/5.0"}

    async def get_hidden(self, url):
        try:
            if self.st:
                await self.st.update(font("🔍 **Extracting link...**"))

            print(f"🔍 Opening episode page: {url[:60]}...")
            html = await fetch_html(url, headers=self.h, timeout=20)
            if not html:
                print("   ❌ No data-url attribute found in page")
                return None

            soup = BeautifulSoup(html, "html.parser")

            for e in soup.find_all(attrs={"data-url": True}):
                try:
                    dec = base64.b64decode(e["data-url"]).decode()
                    if "trdownload" in dec or "http" in dec:
                        print(f"   ✅ Hidden link extracted: {dec[:60]}...")
                        return dec
                except Exception as err:
                    print(f"   ⚠️ Decode error: {err}")
                    pass

            print("   ❌ No data-url attribute found in page")
            return None

        except Exception as e:
            print(f"❌ get_hidden error: {e}")
            traceback.print_exc()
            return None

    def scan_for_quality_links(self, soup, context_name="Main"):
        found = []
        try:
            links = soup.find_all("a", href=True)
            for link in links:
                try:
                    text = link.get_text(strip=True).lower() if link.get_text(strip=True) else ""
                    href = link.get("href")
                    if not href or "javascript" in href.lower():
                        continue

                    quality = None
                    check_text = text + " " + href.lower()

                    if "1080" in check_text:
                        quality = "1080p"
                    elif "720" in check_text:
                        quality = "720p"
                    elif "480" in check_text:
                        quality = "480p"
                    elif "360" in check_text:
                        quality = "360p"

                    if quality:

                        existing_urls = [f["url"] for f in found]
                        if href not in existing_urls:
                            found.append({"quality": quality, "url": href})
                            print(f"      [{context_name}] Found {quality}: {href[:50]}...")
                except Exception:
                    pass
        except Exception as e:
            print(f"      [{context_name}] Scan error: {e}")
        return found

    async def scan_with_iframes(self, soup, page_url):
        all_links = []


        print("   📄 Scanning main page...")
        all_links.extend(self.scan_for_quality_links(soup, "Main"))


        try:
            iframes = soup.find_all("iframe", src=True)
            if iframes:
                print(f"   📦 Found {len(iframes)} iframes, scanning...")
                for i, iframe in enumerate(iframes):
                    try:
                        iframe_url = urllib.parse.urljoin(page_url, iframe["src"])
                        iframe_soup = await fetch_soup(iframe_url, headers=self.h, timeout=20)
                        if iframe_soup:
                            iframe_links = self.scan_for_quality_links(iframe_soup, f"Iframe-{i + 1}")
                            all_links.extend(iframe_links)
                    except Exception:
                        pass
        except Exception as e:
            print(f"   ⚠️ Iframe scan error: {e}")

        return all_links

    async def get_swift(self, hidden):
        try:
            if self.st:
                await self.st.update(font("🚀 **Getting downloading URL...**"))

            print(f"🚀 Opening hidden link: {hidden[:60]}...")
            html, final_url = await fetch_page(hidden, headers=self.h, timeout=20)
            if html is None:
                print("   ℹ️ Using hidden URL for scanning...")
                return hidden

            print(f"   Current URL: {final_url[:60]}...")

            if "multiquality" in final_url:
                print(f"   ✅ Swift from redirect: {final_url}")
                return final_url

            if "aipebel" in final_url or "flash" in final_url:
                m = re.search(r"(https?://[^\"']*swift\.multiquality\.click[^\"']*)", html)
                if m:
                    swift_url = m.group(1).replace("\\", "")
                    print(f"   ✅ Swift from page source: {swift_url}")
                    return swift_url

            print(f"   ℹ️ Using hidden URL for scanning: {hidden[:10]}...")
            return hidden

        except Exception as e:
            print(f"❌ get_swift error: {e}")
            traceback.print_exc()
            return None
