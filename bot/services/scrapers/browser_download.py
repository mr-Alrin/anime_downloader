import asyncio
import os
import time

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from bot.services.scrapers.chrome import _chrome_service, get_chrome_options


def _browser_download_sync(player_url, quality, download_dir, timeout=900):
    driver = None
    try:
        opts = get_chrome_options()
        opts.add_experimental_option("prefs", {
            "download.default_directory": download_dir,
            "download.prompt_for_download": False,
            "download.directory_upgrade": True,
            "profile.default_content_settings.popups": 0,
            "safebrowsing.enabled": True,
        })
        driver = webdriver.Chrome(service=_chrome_service(), options=opts)
        driver.set_page_load_timeout(60)
        before = set(os.listdir(download_dir)) if os.path.exists(download_dir) else set()
        print(f"      🌐 Browser: opening player page...")
        try:
            driver.get(player_url)
        except Exception as e:
            print(f"      ⚠️ Browser: page load issue ({e}), continuing...")
        wait = WebDriverWait(driver, 60)
        btn = None
        try:
            wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, ".download-options a, a.dl-btn")))
        except Exception:
            print("      ❌ Browser: no download buttons appeared")
            return None
        q = quality.lower().replace("p", "")
        # Buttons are populated by JS; wait until at least one has real text
        # (a quality label like 360/720) instead of clicking an empty button.
        btn = None
        for _ in range(15):
            candidates = driver.find_elements(By.CSS_SELECTOR, ".download-options a, a.dl-btn")
            if not candidates:
                candidates = driver.find_elements(By.TAG_NAME, "a")
            for el in candidates:
                try:
                    text = (el.text or "").lower()
                    href = (el.get_attribute("href") or "").lower()
                    if q and (q in text or q in href):
                        btn = el
                        break
                except Exception:
                    continue
            if btn is not None:
                break
            # No match yet: check if any button has a quality label at all
            # (text still populating); if so, keep waiting, else give up.
            any_label = False
            for el in candidates:
                try:
                    t = (el.text or "").lower()
                    if any(x in t for x in ("360", "480", "720", "1080")):
                        any_label = True
                        break
                except Exception:
                    continue
            if any_label:
                break
            time.sleep(2)
        if btn is None:
            print(f"      ❌ Browser: no {quality} download button found")
            return None
        print(f"      🖱️ Browser: clicking '{(btn.text or '').strip()}'...")
        try:
            btn.click()
        except Exception:
            driver.execute_script("arguments[0].click();", btn)
        deadline = time.time() + timeout
        last_size = 0
        stable_since = None
        while time.time() < deadline:
            time.sleep(2)
            if not os.path.isdir(download_dir):
                continue
            now_files = set(os.listdir(download_dir))
            new_files = [f for f in now_files - before
                         if not f.endswith((".crdownload", ".tmp", ".part", ".aria2"))
                         and f != "cookies.txt"]
            partial = [f for f in now_files - before
                       if f.endswith((".crdownload", ".tmp", ".part"))]
            if partial:
                stable_since = None
                continue
            if not new_files:
                continue
            fp = os.path.join(download_dir, new_files[0])
            try:
                sz = os.path.getsize(fp)
            except Exception:
                continue
            if sz == 0:
                continue
            if sz == last_size:
                if stable_since is None:
                    stable_since = time.time()
                elif time.time() - stable_since >= 3:
                    print(f"      ✅ Browser: downloaded {new_files[0]} ({sz} bytes)")
                    return fp
            else:
                last_size = sz
                stable_since = None
        print("      ❌ Browser: download timed out")
        return None
    except Exception as e:
        print(f"      ❌ Browser download error: {e}")
        return None
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


async def browser_download_file(player_url, quality, download_dir, timeout=900):
    if not player_url or not player_url.startswith("http"):
        return None
    os.makedirs(download_dir, exist_ok=True)
    return await asyncio.to_thread(
        _browser_download_sync, player_url, quality, download_dir, timeout
    )
