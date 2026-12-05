
import asyncio
import re
import time

from selenium import webdriver
from selenium.webdriver.common.by import By

from bot.services.scrapers.chrome import _chrome_service, get_chrome_options


def get_driver():
    return webdriver.Chrome(service=_chrome_service(), options=get_chrome_options())


def _selenium_resolve_cdn_sync(url):
    driver = None
    try:
        driver = get_driver()
        driver.set_page_load_timeout(45)
        driver.get(url)
        time.sleep(10)

        for _step in range(5):
            current_url = driver.current_url
            if "cdn/ziptron" in current_url:
                return current_url

            cdn_match = re.search(
                r"(https?://[^\s\"']*cdn/ziptron\.php/?\?[^\s\"']+)",
                driver.page_source,
            )
            if cdn_match:
                return cdn_match.group(1)

            try:
                btn = driver.find_element(By.ID, "mainActionBtn")
                href = btn.get_attribute("href")
                if href and "javascript" not in href.lower() and href != "#":
                    if "cdn/ziptron" in href:
                        return href
                    driver.get(href)
                    time.sleep(8)
                    continue
            except Exception:
                pass

            time.sleep(3)

        final_url = driver.current_url
        if "codedew" in final_url or "multiquality" in final_url:
            return final_url
        return None
    except Exception as e:
        print(f"   ❌ Selenium resolve error: {e}")
        return None
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


async def selenium_resolve_cdn(url):
    return await asyncio.to_thread(_selenium_resolve_cdn_sync, url)


def _selenium_get_quality_links_sync(url, timeout=60):
    driver = None
    try:
        driver = get_driver()
        driver.set_page_load_timeout(45)
        try:
            driver.get(url)
        except Exception as e:


            print(f"   ⚠️ Selenium page-load issue (continuing): {e}")

        from selenium.webdriver.support.ui import WebDriverWait

        def _links_ready(d):
            try:
                for a in d.find_elements(
                    By.CSS_SELECTOR, ".download-options a"
                ):
                    href = a.get_attribute("href") or ""
                    if href.startswith("http"):
                        return True
            except Exception:
                pass
            return False

        try:
            WebDriverWait(driver, timeout).until(_links_ready)
        except Exception:
            print("   ⚠️ Selenium: no download buttons appeared in time")
            return [], []

        links = []
        for a in driver.find_elements(By.CSS_SELECTOR, ".download-options a"):
            try:
                href = (a.get_attribute("href") or "").strip()
                if not href.startswith("http"):
                    continue
                try:
                    label = (
                        a.find_element(By.CSS_SELECTOR, ".text-lg").text or ""
                    ).strip()
                except Exception:
                    label = ""
                check = (label + " " + href).lower()
                quality = None
                if "1080" in check:
                    quality = "1080p"
                elif "720" in check:
                    quality = "720p"
                elif "480" in check:
                    quality = "480p"
                elif "360" in check:
                    quality = "360p"
                if quality and href not in [x[1] for x in links]:
                    links.append((quality, href))
                    print(f"      [Selenium] ✅ {quality}: {href[:50]}")
            except Exception:
                pass

        try:
            cookies = driver.get_cookies()
        except Exception:
            cookies = []
        return links, cookies
    except Exception as e:
        print(f"   ❌ Selenium quality-links error: {e}")
        return [], []
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


async def selenium_get_quality_links(url, timeout=60):
    return await asyncio.to_thread(
        _selenium_get_quality_links_sync, url, timeout
    )
