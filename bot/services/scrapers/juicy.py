
import asyncio
import base64
import http.client
import json
import os
import re
import secrets
import socket
import ssl
import time
import urllib.parse

import aiohttp
from bs4 import BeautifulSoup

from .http import BROWSER_UA

_CHROME_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
)


def _parse_juicy(page):
    i = page.find("window.juicyData")
    if i < 0:
        return None
    j = page.find("{", i)
    if j < 0:
        return None
    depth = 0
    k = j
    instr = False
    esc = False
    while k < len(page):
        c = page[k]
        if instr:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                instr = False
        else:
            if c == '"':
                instr = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    break
        k += 1
    try:
        return json.loads(page[j : k + 1])
    except Exception:
        return None


def _norm_quality(label):
    m = re.search(r"(1080|720|480|360)", (label or ""))
    return f"{m.group(1)}p" if m else None


class _PreconnectedHTTPS(http.client.HTTPSConnection):

    def __init__(self, host, sock, **kw):
        super().__init__(host, **kw)
        self._presock = sock

    def connect(self):
        self.sock = self._presock


def _open_tunnel(host):
    last_exc = None
    for _attempt in range(2):
        try:
            return _open_tunnel_once(host)
        except Exception as e:
            last_exc = e
            print(f"      ⚠️ Juicy tunnel attempt failed: {e}")
    raise last_exc


def _open_tunnel_once(host):
    raw = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or ""
    if raw:
        u = urllib.parse.urlparse(raw)
        sock = socket.create_connection((u.hostname, u.port or 3128), timeout=20)
        creds = base64.b64encode(
            f"{u.username}:{u.password or ''}".encode()
        ).decode()
        sock.sendall(
            f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n"
            f"Proxy-Authorization: Basic {creds}\r\n\r\n".encode()
        )
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                raise RuntimeError("proxy closed the CONNECT")
            buf += chunk
        if b"200" not in buf.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"proxy CONNECT failed: {buf[:80]!r}")
    else:
        sock = socket.create_connection((host, 443), timeout=20)
    ctx = ssl.create_default_context()
    return ctx.wrap_socket(sock, server_hostname=host)


def _juicy_sync(player_url, timeout=60):
    try:
        u = urllib.parse.urlparse(player_url)
        host = u.hostname
        path = u.path or "/"
        if u.query:
            path += "?" + u.query
        tls = _open_tunnel(host)
        conn = _PreconnectedHTTPS(host, tls, timeout=timeout)
        try:

            conn.request("GET", path, headers={
                "User-Agent": _CHROME_UA,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            })
            r = conn.getresponse()
            page = r.read().decode("utf-8", "replace")
            if r.status != 200:
                print(f"      ❌ Juicy player GET {r.status}")
                return []
            jd = _parse_juicy(page)
            if not jd or "data" not in jd:
                print("      ❌ Juicy: no juicyData on player page")
                return []
            data = jd["data"]
            token = data.get("token")
            routes = data.get("routes") or {}
            ping_path = routes.get("ping")
            links_path = routes.get("links")
            if not token or not ping_path or not links_path:
                print("      ❌ Juicy: token/routes missing")
                return []
            if not ping_path.startswith("/"):
                ping_path = urllib.parse.urljoin(player_url, ping_path)
                ping_path = urllib.parse.urlparse(ping_path).path
            if not links_path.startswith("/"):
                links_path = urllib.parse.urljoin(player_url, links_path)
                links_path = urllib.parse.urlparse(links_path).path

            api_hdrs = {
                "User-Agent": _CHROME_UA,
                "Content-Type": "application/json",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": player_url,
                "Sec-Fetch-Dest": "empty",
                "Sec-Fetch-Mode": "cors",
                "Sec-Fetch-Site": "same-origin",
            }


            ping_hdrs = dict(api_hdrs)
            ping_hdrs["Accept"] = "*/*"
            body = json.dumps({
                "_token": token,
                "__type": "dawn",
                "pingID": secrets.token_hex(16),
            })
            conn.request("POST", ping_path, body=body, headers=ping_hdrs)
            r = conn.getresponse()
            r.read()
            if r.status not in (200, 201, 202, 204):
                print(f"      ❌ Juicy ping {r.status}")
                return []
            time.sleep(2)

            links_hdrs = dict(api_hdrs)
            links_hdrs["Accept"] = "application/json"
            body = json.dumps({"captcha": None, "_token": token})
            conn.request("POST", links_path, body=body, headers=links_hdrs)
            r = conn.getresponse()
            raw = r.read()
            if r.status != 200:
                print(f"      ❌ Juicy links {r.status}: {raw[:120]!r}")
                return []
            try:
                d = json.loads(raw)
            except Exception:
                print("      ❌ Juicy links: bad JSON")
                return []
            if not d.get("success"):
                print(f"      ❌ Juicy links: success=false: {str(d)[:150]}")
                return []
            out = []
            for q in d.get("qualities") or []:
                quality = _norm_quality(q.get("label"))
                link = q.get("link")
                if quality and link and link.startswith("http"):
                    out.append((quality, link))
            print(f"      ✅ Juicy: {[q for q, _ in out]}")
            return out
        finally:
            try:
                conn.close()
            except Exception:
                pass
    except Exception as e:
        print(f"      ❌ Juicy error: {e}")
        return []


async def _follow_chain(start_url):
    timeout_obj = aiohttp.ClientTimeout(total=30)
    connector = aiohttp.TCPConnector(ssl=False)
    url = start_url
    async with aiohttp.ClientSession(
        headers={"User-Agent": BROWSER_UA},
        timeout=timeout_obj,
        connector=connector,
    ) as session:
        for _hop in range(6):
            try:
                async with session.get(url, allow_redirects=True) as resp:
                    if resp.status != 200:
                        return None
                    url = str(resp.url)
                    html = await resp.text()
            except Exception:
                return None
            if "window.juicyData" in html:
                return url
            soup = BeautifulSoup(html, "html.parser")








            form = None
            for f in soup.find_all("form"):
                names = {i.get("name") for i in f.find_all("input")}
                if f.get("id") == "landing" or "rtiwatch" in names:
                    form = f
                    break
            if form:
                data = {
                    i.get("name"): i.get("value", "")
                    for i in form.find_all("input", attrs={"name": True})
                }
                action = form.get("action") or url
                try:
                    async with session.post(
                        urllib.parse.urljoin(url, action),
                        data=data, allow_redirects=True,
                    ) as resp:
                        if resp.status != 200:
                            return None
                        url = str(resp.url)
                        html = await resp.text()
                except Exception:
                    return None
                if "window.juicyData" in html:
                    return url
                soup = BeautifulSoup(html, "html.parser")
                iframe = soup.find("iframe", src=True)
                if iframe:
                    return urllib.parse.urljoin(url, iframe["src"])
                continue

            hidden = None
            for e in soup.find_all(attrs={"data-url": True}):
                try:
                    dec = base64.b64decode(e["data-url"]).decode()
                except Exception:
                    continue
                if "trdownload" in dec or "download" in dec:
                    hidden = dec
                    break
                if hidden is None:
                    hidden = dec
            if hidden:
                url = hidden
                continue


            iframe = soup.find("iframe", src=True)
            if iframe:
                return urllib.parse.urljoin(url, iframe["src"])
            return None
    return None


async def juicy_get_quality_links(start_url, timeout=120):
    player_url = None
    try:
        player_url = await asyncio.wait_for(
            _follow_chain(start_url), timeout=45
        )
    except Exception as e:
        print(f"      ❌ Juicy chain error: {e}")
        return [], None
    if not player_url:
        print("      ❌ Juicy: no player page found")
        return [], None
    print(f"      🎬 Juicy player: {player_url[:70]}...")
    links = await asyncio.to_thread(_juicy_sync, player_url, 60)
    return links, player_url
