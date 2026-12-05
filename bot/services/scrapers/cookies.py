
import time
import urllib.parse
from email.utils import parsedate_to_datetime


def save_cookies_netscape(cookies, path):
    with open(path, "w") as f:
        f.write("# Netscape HTTP Cookie File\n")
        for cookie in cookies:
            domain = cookie.get("domain", "")
            if not domain.startswith("."):
                domain = "." + domain
            path_val = cookie.get("path", "/")
            secure = "TRUE" if cookie.get("secure") else "FALSE"
            expires = str(int(cookie.get("expiry", time.time() + 3600)))
            name = cookie.get("name", "")
            value = cookie.get("value", "")
            f.write(f"{domain}\tTRUE\t{path_val}\t{secure}\t{expires}\t{name}\t{value}\n")


def jar_to_dicts(jar, default_url):
    default_domain = urllib.parse.urlparse(default_url).hostname or ""
    cookies = []
    try:
        items = list(jar)
    except Exception:
        return cookies
    for morsel in items:
        try:
            domain = morsel.get("domain") or default_domain
            path = morsel.get("path") or "/"
            secure = bool(morsel.get("secure"))
            expires_raw = morsel.get("expires") or ""
            try:
                expires = int(parsedate_to_datetime(expires_raw).timestamp())
            except Exception:
                expires = int(time.time()) + 3600
            cookies.append({
                "domain": domain,
                "path": path,
                "secure": secure,
                "expiry": expires,
                "name": morsel.key,
                "value": morsel.value,
            })
        except Exception:
            continue
    return cookies
