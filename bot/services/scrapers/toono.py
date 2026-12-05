
import re
import traceback

from bot.utils.font import font

from .http import fetch_soup





class Finder:
    def __init__(self, st=None):
        self.st = st

    async def get_info(self, url):
        try:
            if self.st:
                await self.st.update(font("📂 **Fetching series...**"))

            soup = await fetch_soup(url, timeout=20)
            if not soup:
                print("Finder Error: page load failed!")
                return None, None, None, []


            title = "Unknown"
            h1 = soup.find("h1")
            if h1:
                title = h1.get_text(strip=True)




            eps = []
            seen_keys = set()

            all_links = soup.find_all("a", href=True)
            print(f"🔍 Total links found: {len(all_links)}")

            for a in all_links:
                href = a["href"]
                text = a.get_text(" ", strip=True)

                if "/episode/" not in href.lower():
                    continue

                season = 1
                episode = 0


                season_ep_match = re.search(r"-(\d+)x(\d+)", href)
                if season_ep_match:
                    season = int(season_ep_match.group(1))
                    episode = int(season_ep_match.group(2))


                if not episode:
                    se_match = re.search(r"S(\d+)\s*E(\d+)", text, re.I)
                    if se_match:
                        season = int(se_match.group(1))
                        episode = int(se_match.group(2))

                if not episode:
                    m = re.search(r"(?:Episode|Ep|EP|E)[\s\.\-:]*(\d+)", text, re.I)
                    if m:
                        episode = int(m.group(1))

                if not episode:
                    m = re.search(r"-(\d+)/?$", href)
                    if m:
                        episode = int(m.group(1))

                if not episode:
                    m = re.search(r"episode[/\-](\d+)", href, re.I)
                    if m:
                        episode = int(m.group(1))


                if episode > 0:
                    key = (season, episode)

                    if key not in seen_keys:
                        full_url = href
                        if not href.startswith("http"):
                            if href.startswith("/"):
                                base = "/".join(url.split("/")[:3])
                                full_url = base + href
                            else:
                                full_url = url.rstrip("/") + "/" + href

                        eps.append((season, episode, full_url))
                        seen_keys.add(key)
                        print(f"   ✅ S{season:02d}E{episode:02d} found")

            if not eps:
                print("❌ No episodes found!")
                return None, None, None, []


            eps.sort(key=lambda x: (x[0], x[1]))


            seasons = {}
            for s, e, u in eps:
                if s not in seasons:
                    seasons[s] = []
                seasons[s].append((e, u))

            last_season = max(seasons.keys())
            last_season_eps = seasons[last_season]
            last_season_eps.sort(key=lambda x: x[0])
            latest_ep = last_season_eps[-1][0]

            print(f"\n{'=' * 40}")
            print(f"📊 Total Seasons: {len(seasons)}")
            for s in sorted(seasons.keys()):
                print(f"   Season {s}: {len(seasons[s])} episodes")
            print(f"✅ Latest: Season {last_season}, Episode {latest_ep}")
            print(f"{'=' * 40}\n")

            return title, last_season, latest_ep, eps

        except Exception as e:
            print(f"Finder Error: {e}")
            traceback.print_exc()
            return None, None, None, []

    async def get_latest_from_home(self, url):
        try:
            if self.st:
                await self.st.update(font("🏠 **Checking home page...**"))
            soup = await fetch_soup(url, timeout=20)
            if not soup:
                return None
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "/episode/" in href or "/series/" in href:
                    return href
            return None
        except Exception:
            return None
