
import aiohttp
from bs4 import BeautifulSoup

BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)

DEFAULT_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


async def fetch_page(url, headers=None, timeout=20):
    try:
        timeout_obj = aiohttp.ClientTimeout(total=timeout)
        connector = aiohttp.TCPConnector(ssl=False)
        async with aiohttp.ClientSession(
            headers=headers or DEFAULT_HEADERS,
            timeout=timeout_obj,
            connector=connector,
        ) as session:
            async with session.get(url, allow_redirects=True) as resp:
                final_url = str(resp.url)
                if resp.status == 200:
                    return await resp.text(), final_url
                print(f"      ❌ HTTP {resp.status} for {url[:60]}...")
                return None, final_url
    except Exception as e:
        print(f"      ❌ HTTP fetch error ({url[:60]}...): {e}")
        return None, url


async def fetch_html(url, headers=None, timeout=20):
    html, _final_url = await fetch_page(url, headers, timeout)
    return html


async def fetch_soup(url, headers=None, timeout=20):
    html = await fetch_html(url, headers, timeout)
    if html:
        return BeautifulSoup(html, "html.parser")
    return None


def scan_quality_links(soup, found_links, downloaded_qualities, allow_fhd, skip_rare, tag="✅", seen=None):
    """Collect (quality, href) pairs from <a> tags.

    `seen` (optional set) records EVERY quality the page lists, even
    ones already in downloaded_qualities — the top-up path uses it to
    tell "the page offers only qualities we already have" apart from
    "the page could not be read at all".
    """
    for link in soup.find_all("a", href=True):
        try:
            text = (link.get_text() or "").strip().lower()
            href = link.get("href") or ""
            if not href or "javascript" in href.lower():
                continue
            if skip_rare and ("rareanimes" in href or "raretoonsindia" in href):
                continue

            check = text + " " + href.lower()
            quality = None

            if "1080" in check or (allow_fhd and "fhd" in check):
                quality = "1080p"
            elif "720" in check:
                quality = "720p"
            elif "480" in check:
                quality = "480p"
            elif "360" in check:
                quality = "360p"


            if quality:
                if seen is not None:
                    seen.add(quality)
                if quality not in downloaded_qualities:
                    if href not in [x[1] for x in found_links]:
                        found_links.append((quality, href))
                        print(f"      {tag} {quality}: {href[:50]}")
        except Exception:
            pass
