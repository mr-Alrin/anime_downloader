
import re
import traceback

from bot.utils.font import font

from .http import fetch_soup





class AnimeDubHindiFinder:

    def __init__(self, st=None):
        self.st = st
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }

    async def get_soup(self, url):
        try:
            soup = await fetch_soup(url, headers=self.headers, timeout=15)
            if soup is None:
                print("❌ AnimeDubHindi connection error: empty response")
            return soup
        except Exception as e:
            print(f"❌ AnimeDubHindi connection error: {e}")
            return None

    def clean_title(self, raw_title):
        title = raw_title


        title = re.sub(r"\s*[-|]\s*(Anime\s*Dub\s*Hindi|AnimeDubHindi).*$", "", title, flags=re.I)


        title = re.sub(r"\s*(Hindi|Tamil|Telugu|English|Japanese|Multi\s*Audio).*$", "", title, flags=re.I)


        season_match = re.search(r"Season\s*(\d+)", title, re.I)
        season_num = season_match.group(1) if season_match else None


        title = re.sub(r"\s*Season\s*\d+.*$", "", title, flags=re.I)
        title = title.strip()

        return title, season_num

    async def get_info(self, url):
        try:
            if self.st:
                await self.st.update(font("🔍 **Scanning AnimeDubHindi...**"))

            print(f"\n{'=' * 50}")
            print("🎬 AnimeDubHindi Finder")
            print(f"🔗 URL: {url}")
            print(f"{'=' * 50}")

            soup = await self.get_soup(url)
            if not soup:
                return None, None, None, None, {}


            title = "Unknown"
            season_num = 1
            if soup.title:
                raw_title = soup.title.string.strip()
                title, detected_season = self.clean_title(raw_title)
                if detected_season:
                    season_num = int(detected_season)

            print(f"🎬 Title: {title}")
            print(f"🏝️ Season: {season_num}")


            redirect_url = None
            for link in soup.find_all("a", href=True):
                href = link["href"]
                if "links.animedubhindi" in href:
                    redirect_url = href
                    break

            if not redirect_url:
                print("❌ Redirect URL not found!")
                return title, season_num, None, None, {}

            print(f"✅ Episode Page: {redirect_url}")

            if self.st:
                await self.st.update(font(f"📺 **{title}**\n\n🔍 **Fetching episodes...**"))


            episodes = await self.parse_episodes(redirect_url)

            if not episodes:
                return title, season_num, None, redirect_url, {}


            latest_ep = max(episodes.keys()) if episodes else 0

            print(f"📺 Latest Episode: {latest_ep}")
            print(f"{'=' * 50}\n")

            return title, season_num, latest_ep, redirect_url, episodes

        except Exception as e:
            print(f"❌ AnimeDubHindiFinder error: {e}")
            traceback.print_exc()
            return None, None, None, None, {}

    async def parse_episodes(self, redirect_url):
        soup = await self.get_soup(redirect_url)
        if not soup:
            return {}

        episodes = {}
        current_ep = 0
        ep_pattern = re.compile(r"Episode\s*[:\-\s]*0?(\d+)", re.I)

        for tag in soup.find_all(["p", "h1", "h2", "h3", "div", "li", "a", "strong", "span"]):
            text = tag.get_text(" ", strip=True)


            if tag.name != "a":
                ep_match = ep_pattern.search(text)
                if ep_match and len(text) < 50:
                    current_ep = int(ep_match.group(1))
                    if current_ep not in episodes:
                        episodes[current_ep] = {"qualities": {}, "multi_links": {}}


            if tag.name == "a":
                href = tag.get("href", "")
                link_text = tag.get_text(strip=True).lower()

                if not href:
                    continue

                if current_ep == 0:
                    current_ep = 1

                if current_ep not in episodes:
                    episodes[current_ep] = {"qualities": {}, "multi_links": {}}


                if "links.animedubhindi" in href or "re.php" in href:
                    quality = None
                    if "1080" in link_text:
                        quality = "1080P"
                    elif "720" in link_text:
                        quality = "720P"
                    elif "480" in link_text:
                        quality = "480P"
                    elif "360" in link_text:
                        quality = "360P"
                    elif "multi" in link_text:
                        parent_text = tag.parent.get_text() if tag.parent else ""
                        if "1080" in parent_text:
                            quality = "1080P"
                        elif "720" in parent_text:
                            quality = "720P"
                        elif "480" in parent_text:
                            quality = "480P"
                        elif "360" in parent_text:
                            quality = "360P"

                    if quality and quality not in episodes[current_ep]["multi_links"]:

                        if not href.startswith("http"):
                            base_url = redirect_url.split("/episode/")[0] if "/episode/" in redirect_url else "https://links.animedubhindi.me"
                            if href.startswith("/"):
                                href = base_url + href
                            else:
                                href = base_url + "/" + href

                        episodes[current_ep]["multi_links"][quality] = href
                        print(f"   Episode {current_ep}: {quality} Multi ✓")


                elif "gdflix" in href.lower() and "/file/" in href:

                    quality = await self.get_quality_from_gdflix(href)
                    if quality and quality not in episodes[current_ep]["qualities"]:
                        episodes[current_ep]["qualities"][quality] = href
                        print(f"   Episode {current_ep}: {quality} GDFlix ✓")

        print(f"\n📊 Total Episodes: {len(episodes)}")
        for ep, data in episodes.items():
            multi_count = len(data.get("multi_links", {}))
            gdflix_count = len(data.get("qualities", {}))
            print(f"   Ep {ep}: {multi_count} Multi links, {gdflix_count} GDFlix links")

        return episodes

    async def get_quality_from_gdflix(self, gdflix_url):
        try:
            soup = await self.get_soup(gdflix_url)
            if soup and soup.title:
                title = soup.title.string.strip()


                if " HQ " in title.upper():
                    return None


                qual_match = re.search(r"\b(360p|480p|720p|1080p)\b", title, re.I)
                if qual_match:
                    q = qual_match.group(1).upper()
                    if not q.endswith("P"):
                        q += "P"
                    return q
        except Exception:
            pass
        return None

    async def check_new_episodes(self, redirect_url, last_known_ep):
        episodes = await self.parse_episodes(redirect_url)

        if not episodes:
            return None, None

        latest = max(episodes.keys())

        if latest > last_known_ep:
            return latest, episodes.get(latest, {})

        return None, None





class RareAnimesFinder:

    def __init__(self, st=None):
        self.st = st
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }

    async def get_soup(self, url):
        try:
            soup = await fetch_soup(url, headers=self.headers, timeout=15)
            if soup is None:
                print("❌ Connection error: empty response")
            else:
                return soup
        except Exception as e:
            print(f"❌ Connection error: {e}")
        # Fallback (5 Dec 2026): plain aiohttp requests get a Cloudflare
        # 403 ("Your request was blocked") from the VPS datacenter IP,
        # while a browser loads the site fine. curl_cffi with a Chrome
        # TLS fingerprint (same trick as AnimeSalt) is tried next.
        try:
            import asyncio as _asyncio
            from curl_cffi import requests as _crequests
            from bs4 import BeautifulSoup as _BS
            def _get():
                r = _crequests.get(url, headers=self.headers, timeout=20,
                                   impersonate="chrome", allow_redirects=True)
                return r.status_code, r.text
            status, text = await _asyncio.to_thread(_get)
            print(f"   🔄 RareAnimes curl_cffi: HTTP {status}")
            if status == 200 and text:
                return _BS(text, "html.parser")
        except Exception as e:
            print(f"❌ RareAnimes curl_cffi fallback error: {e}")
        return None

    async def get_info(self, url):
        try:
            if self.st:
                await self.st.update(font("🔍 **Scanning RareAnimes...**"))

            print(f"\n{'=' * 50}")
            print("🎭 RareAnimes Finder")
            print(f"🔗 URL: {url}")
            print(f"{'=' * 50}")

            soup = await self.get_soup(url)
            if not soup:
                print("❌ Website load failed!")
                return None, None, None, []


            title = "Unknown"
            if soup.title:
                raw_title = soup.title.string.strip()

                title = re.sub(r"\s*[-|]\s*(Rare\s*Toons?\s*India|RareAnimes).*$", "", raw_title, flags=re.I)
                title = re.sub(r"\s*(Hindi\s*Dubbed\s*)?Episodes?\s*Download.*$", "", title, flags=re.I)
                title = title.strip()


            season = 1
            season_match = re.search(r"season[- ]?(\d+)", url, re.I)
            if not season_match:
                season_match = re.search(r"season[- ]?(\d+)", raw_title if soup.title else "", re.I)
            if season_match:
                season = int(season_match.group(1))

            print(f"🎬 Title: {title}")
            print(f"🏝️ Season: {season}")

            if self.st:
                await self.st.update(font(f"📺 **{title}**\n\n🔍 Finding episodes..."))


            content_div = soup.find("div", class_="entry-content")
            if not content_div:
                content_div = soup.find("div", class_="post-content")
            if not content_div:
                content_div = soup.find("article")
            if not content_div:
                content_div = soup




            all_episodes = []
            all_links = content_div.find_all("a")

            keywords = [
                "watchmultiquality", "watchmultquality", "multiquality",
                "multi-quality", "multquality",
            ]

            for link in all_links:
                text = link.get_text().strip()
                clean_text = text.lower().replace(" ", "").replace("-", "").replace("_", "")
                href = link.get("href")

                if not href:
                    continue


                is_quality_link = False
                for keyword in keywords:
                    if keyword.replace("-", "") in clean_text:
                        is_quality_link = True
                        break

                if not is_quality_link:
                    continue


                ep_num = None
                ep_match = re.search(r"episode[_\s-]*(\d+)|ep[_\s-]*(\d+)|e(\d+)", text, re.IGNORECASE)
                if ep_match:
                    ep_num = int(ep_match.group(1) or ep_match.group(2) or ep_match.group(3))


                has_hindi = "hindi" in text.lower()

                all_episodes.append({
                    "text": text,
                    "url": href,
                    "episode_number": ep_num,
                    "has_hindi": has_hindi,
                })

            if not all_episodes:
                print("❌ No episodes found!")
                return title, season, None, []


            seen_urls = set()
            unique_episodes = []
            for ep in all_episodes:
                if ep["url"] not in seen_urls:
                    seen_urls.add(ep["url"])
                    unique_episodes.append(ep)

            all_episodes = unique_episodes

            print(f"\n✅ Total {len(all_episodes)} episode(s) found")


            for ep in all_episodes:
                hindi_mark = "🇮🇳" if ep["has_hindi"] else "  "
                ep_mark = f"[EP{ep['episode_number']}]" if ep["episode_number"] else "[???]"
                print(f"   {hindi_mark} {ep_mark} {ep['text'][:50]}...")




            hindi_episodes = [ep for ep in all_episodes if ep["has_hindi"]]

            if hindi_episodes:
                numbered_hindi = [ep for ep in hindi_episodes if ep["episode_number"] is not None]
                if numbered_hindi:
                    selected = max(numbered_hindi, key=lambda x: x["episode_number"])
                    print(f"\n🎯 Selection: Highest Hindi Episode (EP{selected['episode_number']})")
                else:
                    selected = hindi_episodes[-1]
                    print("\n🎯 Selection: Last Hindi Episode")
            else:
                numbered = [ep for ep in all_episodes if ep["episode_number"] is not None]
                if numbered:
                    selected = max(numbered, key=lambda x: x["episode_number"])
                    print(f"\n🎯 Selection: Highest Episode (EP{selected['episode_number']})")
                else:
                    selected = all_episodes[-1]
                    print("\n🎯 Selection: Last Episode")

            latest_ep = selected["episode_number"] or len(all_episodes)

            print(f"📺 Selected: {selected['text'][:50]}...")
            print(f"🔗 URL: {selected['url'][:60]}...")
            print(f"{'=' * 50}\n")


            episodes_list = []
            for ep in all_episodes:
                ep_num = ep["episode_number"] or (all_episodes.index(ep) + 1)
                episodes_list.append((season, ep_num, ep["url"]))

            return title, season, latest_ep, episodes_list

        except Exception as e:
            print(f"❌ RareAnimesFinder error: {e}")
            traceback.print_exc()
            return None, None, None, []

    async def resolve_codedew(self, codedew_url):
        print("⏳ Resolving Codedew...")
        print(f"🔗 URL: {codedew_url[:60]}...")

        soup = await self.get_soup(codedew_url)
        if not soup:
            print("❌ Page load failed!")
            return None


        download_btn = soup.find("a", id="mainActionBtn")
        if download_btn and download_btn.get("href"):
            link = download_btn["href"]
            if "javascript" in link.lower():
                print("❌ JavaScript link (invalid)")
                return None

            print("✅ Resolved!")
            print(f"🔗 Player URL: {link[:60]}...\n")
            return link

        print("❌ Download button not found!")
        return None

    async def resolve_codedew_async(self, codedew_url):
        return await self.resolve_codedew(codedew_url)
