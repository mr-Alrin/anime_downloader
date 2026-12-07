
import asyncio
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

            # Episodes from this page (a season page). A multi-season
            # show resolves to an all-season INDEX page instead
            # (e.g. /naruto-shippuden/ -> "...-all-season-..."), which
            # has no episode links at all — only "Season N" links. Then
            # follow every season page and aggregate.
            season_eps = self._parse_episodes_from_soup(soup, season)
            if season_eps:
                return self._build_result(title, season, season_eps)

            season_links = self._season_links(soup, url)
            if not season_links:
                print("❌ No episodes found!")
                return title, season, None, []
            print(f"   📑 Index page — following {len(season_links)} season page(s)...")
            all_eps = []
            last_season = season
            sem = asyncio.Semaphore(5)

            async def _fetch_season(snum, surl):
                async with sem:
                    ssoup = await self.get_soup(surl)
                    if not ssoup:
                        return []
                    return self._numbered(
                        self._parse_episodes_from_soup(ssoup, snum), snum
                    )

            results = await asyncio.gather(
                *[_fetch_season(snum, surl) for snum, surl in season_links],
                return_exceptions=True,
            )
            for (snum, _surl), res in zip(season_links, results):
                if isinstance(res, Exception) or not res:
                    continue
                last_season = max(last_season, snum)
                all_eps.extend(res)
            if not all_eps:
                print("❌ No episodes found!")
                return title, season, None, []
            return self._build_result(title, last_season, all_eps)

        except Exception as e:
            print(f"❌ RareAnimesFinder error: {e}")
            traceback.print_exc()
            return None, None, None, []

    # --- episode parsing (7 Dec 2026, RareAnimes fix) -----------------
    # The episode links themselves say only "WatchMultQuality" — no
    # number anywhere in the link text. The number lives in the
    # heading just above the links block:
    #   <p>Episode 01 – Legendary Class</p><hr/>
    #   <p>Hindi – [ WatchMultQuality ] [ HubCloud ] ...</p>
    # So the page is walked in document order, tracking the current
    # episode from those headings (same pattern as
    # AnimeDubHindiFinder.parse_episodes). A link with no heading
    # before it falls back to the old link-text regex, then to its
    # position in the list (1-based, per season page).
    _EP_HEADING_RE = re.compile(r"^Episode\s*0?(\d+)\b", re.I)
    _EP_LINK_RE = re.compile(r"episode[_\s-]*(\d+)|ep[_\s-]*(\d+)|e(\d+)", re.I)
    _QUALITY_KEYWORDS = (
        "watchmultiquality", "watchmultquality", "multiquality",
        "multi-quality", "multquality",
    )

    def _content_div(self, soup):
        content_div = soup.find("div", class_="entry-content")
        if not content_div:
            content_div = soup.find("div", class_="post-content")
        if not content_div:
            content_div = soup.find("article")
        if not content_div:
            content_div = soup
        return content_div

    def _parse_episodes_from_soup(self, soup, season):
        """[{'text','url','episode_number','has_hindi'}] for one season page."""
        content_div = self._content_div(soup)
        found = []
        current_ep = None
        for el in content_div.find_all(
            ["p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "div", "span", "strong", "a"]
        ):
            if el.name == "a":
                href = el.get("href")
                if not href:
                    continue
                text = el.get_text().strip()
                clean_text = text.lower().replace(" ", "").replace("-", "").replace("_", "")
                if not any(k.replace("-", "") in clean_text for k in self._QUALITY_KEYWORDS):
                    continue
                ep_num = current_ep
                if ep_num is None:
                    ep_match = self._EP_LINK_RE.search(text)
                    if ep_match:
                        ep_num = int(ep_match.group(1) or ep_match.group(2) or ep_match.group(3))
                found.append({
                    "text": text,
                    "url": href,
                    "episode_number": ep_num,
                    "has_hindi": "hindi" in text.lower(),
                })
                continue
            text = el.get_text(" ", strip=True)
            if text and len(text) < 80:
                m = self._EP_HEADING_RE.match(text)
                if m:
                    current_ep = int(m.group(1))
        return found

    def _season_links(self, soup, url):
        """[(season, url)] for the season pages an index page links to.

        Only links to THIS show's own season pages: the href must be
        on rareanimes.foo, contain 'season-' and the slug of the page
        that was requested (so the nav's links to other shows' seasons
        are ignored)."""
        slug = re.sub(r"^.*/", "", (url or "").rstrip("/"))
        slug = re.sub(r"[^a-z0-9-]", "", slug.lower())
        out = []
        seen = set()
        for link in soup.find_all("a", href=True):
            text = link.get_text(" ", strip=True)
            m = re.match(r"^(?:Watching\s+)?Season\s*(\d+)", text, re.I)
            if not m:
                continue
            href = link.get("href") or ""
            if "season-" not in href.lower():
                continue
            if slug and slug not in href.lower():
                continue
            if "rareanimes" in href.lower() and ".foo" not in href.lower() and ".buzz" not in href.lower():
                continue
            if href in seen:
                continue
            seen.add(href)
            out.append((int(m.group(1)), href))
        out.sort()
        return out[:25]

    def _numbered(self, found, season):
        """(season, ep, url) tuples; unnumbered episodes get their
        1-based position in document order within this season."""
        out = []
        for i, ep in enumerate(found):
            ep_num = ep["episode_number"] or (i + 1)
            out.append((season, ep_num, ep["url"]))
        return out

    def _build_result(self, title, season, found):
        """(title, season, latest_ep, eps) from parsed episode dicts.

        `found` may already be (season, ep, url) tuples (multi-season
        aggregate) or plain dicts from one season page."""
        if found and isinstance(found[0], tuple):
            episodes_list = list(found)
        else:
            episodes_list = self._numbered(found, season)
        # Dedupe by URL, keep first (document order).
        seen_urls = set()
        unique = []
        for item in episodes_list:
            if item[2] not in seen_urls:
                seen_urls.add(item[2])
                unique.append(item)
        episodes_list = unique
        print(f"\n✅ Total {len(episodes_list)} episode(s) found")
        numbered = [ep for ep in episodes_list if ep[1] is not None]
        if numbered:
            latest_ep = max(ep[1] for ep in numbered)
            last_season = max(ep[0] for ep in numbered)
        else:
            latest_ep = len(episodes_list)
            last_season = season
        print(f"📺 Latest: Season {last_season} Ep {latest_ep}")
        print(f"{'=' * 50}\n")
        return title, last_season, latest_ep, episodes_list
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
