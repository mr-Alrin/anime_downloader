
import asyncio
import re
import urllib.parse

import requests
from bs4 import BeautifulSoup

from bot.config import GDFLIX_FINAL_PATTERNS, GDFLIX_INTERMEDIATE_PATTERNS
from bot.utils.font import font

from .http import fetch_page





class GDFlixResolver:

    def __init__(self, st=None):
        self.st = st
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Referer": "https://gdflix.dev/",
        }

    def get_soup(self, url):
        try:
            resp = requests.get(url, headers=self.headers, timeout=15, verify=False)
            if resp.status_code == 200:
                return BeautifulSoup(resp.text, "html.parser")
        except Exception as e:
            print(f"      ❌ GDFlix fetch error: {e}")
        return None

    async def extract_all_methods(self, gdflix_url):
        if self.st:
            await self.st.update(font("🔗 **Extracting download links...**"))

        print(f"   🔍 Extracting from: {gdflix_url[:50]}...")

        all_links = []

        try:
            soup = self.get_soup(gdflix_url)
            if not soup:
                return []


            intermediate_links = []
            direct_links = []

            for link in soup.find_all("a", href=True):
                href = link["href"]
                if not href.startswith("http"):
                    href = urllib.parse.urljoin(gdflix_url, href)


                is_intermediate = False
                link_type = ""

                for pattern in GDFLIX_INTERMEDIATE_PATTERNS:
                    if re.search(pattern, href):
                        is_intermediate = True
                        if "zfile" in pattern:
                            link_type = "Zfile"
                        else:
                            link_type = "BusyCDN"
                        break

                if is_intermediate:
                    intermediate_links.append({"url": href, "type": link_type})
                else:

                    for pattern in GDFLIX_FINAL_PATTERNS:
                        if re.search(pattern, href):
                            direct_links.append(href)
                            break

            print(f"      📊 Found: {len(intermediate_links)} Intermediate | {len(direct_links)} Direct")


            for item in intermediate_links:
                url = item["url"]
                link_type = item["type"]

                print(f"      🔎 Processing {link_type}...")

                if link_type == "Zfile":
                    extracted = self.extract_from_zfile(url)
                    all_links.extend(extracted)
                elif link_type == "BusyCDN":
                    extracted = await self.extract_from_busycdn(url)
                    if extracted:
                        all_links.append(extracted)


            all_links.extend(direct_links)


            all_links = list(set(all_links))

            return all_links

        except Exception as e:
            print(f"      ❌ Extract error: {e}")
            return []

    def extract_from_zfile(self, zfile_url):
        found = []
        try:
            soup = self.get_soup(zfile_url)
            if soup:
                for link in soup.find_all("a", href=True):
                    href = link["href"]
                    for pattern in GDFLIX_FINAL_PATTERNS:
                        if re.search(pattern, href):
                            if href not in found:
                                found.append(href)
                                print(f"         ✅ Zfile: {href[:60]}...")
                            break
        except Exception as e:
            print(f"         ❌ Zfile error: {e}")
        return found

    @staticmethod
    def _url_param(target):
        if target and "url=" in target:
            params = urllib.parse.parse_qs(urllib.parse.urlparse(target).query)
            if "url" in params:
                return params["url"][0]
        return None

    async def extract_from_busycdn(self, busycdn_url):
        try:
            print(f"         🌐 BusyCDN (HTTP): {busycdn_url[:50]}...")
            html, final_url = await fetch_page(busycdn_url, headers=self.headers, timeout=20)
            if html is None:
                return None


            final = self._url_param(final_url)
            if final:
                print("         ✅ BusyCDN extracted!")
                return final

            soup = BeautifulSoup(html, "html.parser")


            redirect_targets = []
            meta_refresh = soup.find("meta", attrs={"http-equiv": re.compile("^refresh$", re.I)})
            if meta_refresh:
                content = meta_refresh.get("content", "")
                if "url=" in content.lower():
                    redirect_targets.append(content.split("url=")[-1].strip().strip("\"").strip("'"))
            for m in re.finditer(
                r"window\.location(?:\.href)?\s*=\s*[\"']([^\"']+)[\"']",
                html,
            ):
                redirect_targets.append(m.group(1))
            for m in re.finditer(r"location\.replace\(\s*[\"']([^\"']+)[\"']", html):
                redirect_targets.append(m.group(1))
            for target in redirect_targets:
                target = urllib.parse.urljoin(final_url, target)
                final = self._url_param(target)
                if final:
                    print("         ✅ BusyCDN extracted!")
                    return final
                if "googleusercontent.com" in target or (".workers.dev" in target and len(target) > 100):
                    print("         ✅ BusyCDN extracted!")
                    return target


            for link in soup.find_all("a", href=True):
                href = link["href"]
                if not href:
                    continue


                if "googleusercontent.com" in href:
                    return href


                if "fastcdn-dl.pages.dev" in href and "url=" in href:
                    final = self._url_param(href)
                    if final:
                        return final


                if ".workers.dev" in href and len(href) > 100:
                    return href

            return None

        except Exception as e:
            print(f"         ❌ BusyCDN error: {e}")
            return None

    def categorize_links(self, links):
        categories = {
            "workers": [],
            "google": [],
            "r2": [],
            "aws": [],
            "other": [],
        }

        for link in links:
            if ".workers.dev" in link:
                categories["workers"].append(link)
            elif "googleusercontent.com" in link:
                categories["google"].append(link)
            elif ".r2.dev" in link:
                categories["r2"].append(link)
            elif "awscdn" in link or "aws-eu" in link:
                categories["aws"].append(link)
            else:
                categories["other"].append(link)

        return categories





class SmartCodedewResolver:

    def __init__(self, st=None):
        self.st = st
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        self.session.verify = False

    def resolve_one_step(self, url, step_number):
        print(f"\n   [STEP {step_number}] 🔍 Codedew URL ke andar ghus raha hoon...")
        print(f"   URL: {url[:70]}...")

        try:

            response = self.session.get(url, timeout=20, allow_redirects=False)




            if response.status_code in [301, 302, 303, 307, 308]:
                location = response.headers.get("Location", "")
                if location:
                    next_url = urllib.parse.urljoin(url, location)
                    print(f"   ➡️ Server Redirect ({response.status_code})")
                    print(f"   🔗 URL {step_number}: {next_url[:70]}...")



                    if "multiquality" in next_url:
                        print("   📄 Multiquality detected, getting HTML...")
                        return self._parse_page_for_link(next_url, step_number)

                    return next_url




            return self._parse_page_for_link(url, step_number, response=response)

        except Exception as e:
            print(f"   ❌ STEP {step_number} ERROR: {e}")
            return None

    def _parse_page_for_link(self, url, step_number, response=None):
        try:
            if response is None:
                response = self.session.get(url, timeout=20)

            soup = BeautifulSoup(response.text, "html.parser")
            landed_url = response.url if hasattr(response, "url") else url

            print(f"   📄 Parsing HTML of: {landed_url[:60]}...")




            meta_refresh = soup.find("meta", attrs={"http-equiv": re.compile("^refresh$", re.I)})
            if meta_refresh:
                content = meta_refresh.get("content", "")
                if "url=" in content.lower():
                    meta_url = content.split("url=")[-1].strip().strip("\"").strip("'")
                    full_url = urllib.parse.urljoin(landed_url, meta_url)

                    display = "Auto-Redirect"
                    if "ad_step" in full_url:
                        display = "Scanning..."
                    elif "cdn/ziptron" in full_url:
                        display = "Finalizing..."

                    print(f"   ✅ STEP {step_number} SUCCESS ({display})")
                    print(f"   🔗 URL {step_number}: {full_url[:70]}...")
                    return full_url




            action_btn = soup.find("a", id="mainActionBtn")
            if action_btn and action_btn.get("href"):
                href = action_btn["href"]
                if href and href != "#" and "javascript" not in href.lower():
                    full_href = urllib.parse.urljoin(landed_url, href)
                    print(f"   ✅ STEP {step_number} SUCCESS (ActionBtn)")
                    print(f"   🔗 URL {step_number}: {full_href[:70]}...")
                    return full_href





            for link in soup.find_all("a", href=True):
                href = link.get("href", "")
                if "cdn/ziptron" in href:
                    full_href = urllib.parse.urljoin(landed_url, href)
                    print(f"   ✅ STEP {step_number} SUCCESS (cdn/ziptron found!)")
                    print(f"   🔗 URL {step_number}: {full_href[:70]}...")
                    return full_href


            for link in soup.find_all("a", href=True):
                href = link.get("href", "")
                text = link.get_text(strip=True)

                if not href or href == "#" or "javascript" in href.lower():
                    continue

                full_href = urllib.parse.urljoin(landed_url, href)


                if full_href.rstrip("/") == url.rstrip("/"):
                    continue
                if full_href.rstrip("/") == landed_url.rstrip("/"):
                    continue


                skip = ["facebook", "twitter", "instagram", "google.com/ads",
                        "desidubanime", "ads.", "tracker"]
                if any(s in full_href.lower() for s in skip):
                    continue


                if "codedew.com" in full_href:
                    display = text[:20] if text else "Button"
                    print(f"   ✅ STEP {step_number} SUCCESS (Found: {display})")
                    print(f"   🔗 URL {step_number}: {full_href[:70]}...")
                    return full_href


            for link in soup.find_all("a", href=True):
                href = link.get("href", "")
                text = link.get_text(strip=True)

                if not href or href == "#" or "javascript" in href.lower():
                    continue

                full_href = urllib.parse.urljoin(landed_url, href)

                if full_href.rstrip("/") == url.rstrip("/"):
                    continue
                if full_href.rstrip("/") == landed_url.rstrip("/"):
                    continue

                skip = ["facebook", "twitter", "instagram", "ads.",
                        "desidubanime", "tracker"]
                if any(s in full_href.lower() for s in skip):
                    continue

                display = text[:20] if text else "Button"
                print(f"   ✅ STEP {step_number} SUCCESS (Found: {display})")
                print(f"   🔗 URL {step_number}: {full_href[:70]}...")
                return full_href

            print(f"   ❌ STEP {step_number} FAIL: Koi link nahi mila")
            return None

        except Exception as e:
            print(f"   ❌ Parse error: {e}")
            return None

    async def resolve(self, initial_url):
        print(f"\n{'=' * 60}")
        print("🔗 CODEDEW RESOLVER (Reference Method)")
        print(f"{'=' * 60}")

        if self.st:
            await self.st.update(font("🔗 **Resolving step by step...**"))

        current_url = initial_url
        visited = set()
        max_steps = 10

        for step in range(1, max_steps + 1):

            if "cdn/ziptron" in current_url:
                print(f"\n{'=' * 60}")
                print("🎉 FINAL DESTINATION URL MIL GAYI 🎉")
                print(f"🎯 Target Link: {current_url}")
                print(f"{'=' * 60}")
                return current_url



            if "ad_step" in current_url:
                check_key = current_url
            else:
                check_key = current_url.split("?")[0]

            if check_key in visited:
                print(f"\n   🔄 LOOP DETECTED at step {step}!")
                print(f"   URL already visited: {current_url[:60]}...")
                print("   Switching to Selenium method...")
                break
            visited.add(check_key)

            if self.st:
                await self.st.update(font(f"🔗 **Step {step}/10...**"))


            next_url = self.resolve_one_step(current_url, step)

            if not next_url:
                print(f"\n   ❌ Resolution stopped at step {step}")
                break


            if "cdn/ziptron" in next_url:
                print(f"\n{'=' * 60}")
                print("🎉 FINAL DESTINATION URL MIL GAYI 🎉")
                print(f"🎯 Target Link: {next_url}")
                print(f"{'=' * 60}")
                return next_url


            if next_url.rstrip("/") == current_url.rstrip("/"):
                print(f"   🔄 Same URL returned at step {step}")
                break

            current_url = next_url
            await asyncio.sleep(0.5)
        else:
            print(f"   ⚠️ Max {max_steps} steps reached without cdn/ziptron")



        from bot.services.selenium_fallback import selenium_resolve_cdn

        return await selenium_resolve_cdn(current_url)
