
import os
import shutil
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service


def get_chrome_options():
    opts = Options()




    opts.page_load_strategy = "eager"
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1920,1080")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    # Chromedriver's default DevTools-over-port mode segfaults it on the
    # VPS (Nodaroo container): session creation kills chromedriver with
    # "Segmentation fault (core dumped)". Pipe mode works there and is
    # what chromedriver itself recommends in its log. Safe on PC too
    # (supported since Chrome 111). Verified 7 Dec 2026 via curl session.
    opts.add_argument("--remote-debugging-pipe")




    proxy = (
        os.getenv("CHROME_PROXY")
        or os.getenv("https_proxy")
        or os.getenv("HTTPS_PROXY")
        or os.getenv("http_proxy")
        or os.getenv("HTTP_PROXY")
    )
    if proxy:
        opts.add_argument(f"--proxy-server={proxy}")


    if os.getenv("CHROME_IGNORE_CERT_ERRORS") == "1":
        opts.add_argument("--ignore-certificate-errors")
    opts.add_argument(
        "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/158.0.0.0 Safari/537.36"
    )
    chrome_binary = os.getenv("CHROME_BINARY") or os.getenv("BRAVE_BINARY")
    if not chrome_binary:

        hardcoded_paths = [
            "/usr/bin/brave-browser",
            "/usr/bin/brave",
            "/usr/bin/brave-browser-stable",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/usr/local/bin/google-chrome",
            "/usr/local/bin/chromium",
            os.path.expanduser("~/.local/bin/google-chrome"),
            os.path.expanduser("~/.local/bin/chromium"),
            "/snap/bin/chromium",
        ]
        for path in hardcoded_paths:
            if os.path.isfile(path):
                chrome_binary = path
                break
    if not chrome_binary:
        for candidate in (
            "brave-browser",
            "brave",
            "google-chrome",
            "google-chrome-stable",
            "chromium",
            "chromium-browser",
            "chrome",
        ):
            chrome_binary = shutil.which(candidate)
            if chrome_binary:
                break
    if chrome_binary and os.path.isfile(chrome_binary):
        opts.binary_location = chrome_binary
    return opts


def _chrome_service():
    configured = os.getenv("CHROMEDRIVER_PATH")
    if configured and os.path.isfile(configured):
        return Service(configured)
    driver = shutil.which("chromedriver")
    if driver:
        return Service(driver)

    hardcoded_drivers = [
        "/usr/local/bin/chromedriver",
        os.path.expanduser("~/.local/bin/chromedriver"),
        "/usr/bin/chromedriver",
        "/usr/lib/chromium/chromedriver",
        "/usr/lib/chromium-browser/chromedriver",
    ]
    for path in hardcoded_drivers:
        if os.path.isfile(path):
            return Service(path)
    raise RuntimeError(
        "No system chromedriver found. Set CHROMEDRIVER_PATH or install "
        "chromium-driver (apt install chromium-driver)."
    )
