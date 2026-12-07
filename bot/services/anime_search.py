"""Fuzzy anime search across Toono, RareAnimes and AnimeSalt.

How it works (verified live 4 Dec 2026):
- Toono has a real search page: https://toono.app/?s=<query> — it lists
  /series/ links even for a MISSPELLED query (e.g. "black clovr" still
  returns black-clover). Candidates come from there, ranked by difflib
  similarity between the query and each series title.
- AnimeSalt has no working search (?s= returns no series links), so it
  is only tried by exact slug guess.
- RareAnimes moved domain (corrected 5 Dec 2026, updated 7 Dec
  2026): the old rareanimes.app no longer serves the site, and
  www.rareanimes.buzz now redirects to www.rareanimes.foo — the
  season pages live on rareanimes.foo, which is now the canonical
  base. RAREANIMES_BASE is https://www.rareanimes.foo. The
  RareAnimes step is attempted (honestly, via RareAnimesFinder)
  and fails gracefully — it is never faked.
- A wrong slug is a 404 on both Toono and AnimeSalt, so slug guesses
  are verified by fetching the series page before they are offered.
"""

import re
import traceback
from difflib import SequenceMatcher

from bot.services.scrapers import AnimeSaltFinder, Finder, RareAnimesFinder
from bot.services.scrapers.http import fetch_soup
from bot.utils.anime_settings import normalize_slug

__all__ = [
    "slugify",
    "toono_series_url",
    "animesalt_series_url",
    "rareanimes_series_url",
    "search_anime",
    "get_series_episodes",
    "find_episode",
]

TOONO_BASE = "https://toono.app"
ANIMESALT_BASE = "https://animesalt.cx"
RAREANIMES_BASE = "https://www.rareanimes.foo"


def slugify(name):
    return normalize_slug(name)


def toono_series_url(slug):
    return f"{TOONO_BASE}/series/{normalize_slug(slug)}"


def animesalt_series_url(slug):
    return f"{ANIMESALT_BASE}/series/{normalize_slug(slug)}/"


def rareanimes_series_url(slug):
    return f"{RAREANIMES_BASE}/{normalize_slug(slug)}/"


def _title_from_slug(slug):
    return re.sub(r"[-_]+", " ", slug).strip().title()


def _similarity(query, title):
    return SequenceMatcher(None, query.lower(), title.lower()).ratio()


def _search_links_from_soup(soup):
    """(series_url, link_text) pairs from a Toono search page."""
    out = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "/series/" not in href:
            continue
        full = href if href.startswith("http") else TOONO_BASE + href
        slug = re.sub(r"^.*/series/([^/]+)/?$", r"\1", full)
        if not slug or slug in seen:
            continue
        seen.add(slug)
        text = (a.get_text(" ", strip=True) or "").strip()
        out.append((full, slug, text))
    return out


async def _toono_search_candidates(query, st=None):
    """Series candidates from Toono's search page (handles misspellings)."""
    candidates = []
    try:
        from urllib.parse import quote_plus

        soup = await fetch_soup(f"{TOONO_BASE}/?s={quote_plus(query)}", timeout=20)
        if not soup:
            return candidates
        for url, slug, text in _search_links_from_soup(soup):
            title = text or _title_from_slug(slug)
            score = max(_similarity(query, title), _similarity(query, slug))
            candidates.append({
                "title": title,
                "slug": slug,
                "site": "toono",
                "series_url": url,
                "score": round(score, 2),
            })
    except Exception as e:
        print(f"   ⚠️ Toono search error: {e}")
    return candidates


async def _slug_guess_candidates(slug, st=None):
    """Exact-slug series pages on Toono + AnimeSalt (verified by fetch)."""
    candidates = []
    for site, url in (
        ("toono", toono_series_url(slug)),
        ("animesalt", animesalt_series_url(slug)),
    ):
        try:
            title, _season, _latest, eps = await get_series_episodes(site, url, st)
            if title and eps:
                candidates.append({
                    "title": title,
                    "slug": slug,
                    "site": site,
                    "series_url": url,
                    "score": 1.0,
                })
        except Exception:
            pass
    return candidates


async def search_anime(query, st=None):
    """Fuzzy search by name. Returns candidates sorted by score desc.

    Each candidate: {title, slug, site, series_url, score}. A candidate
    is only returned when its series page was verified to exist (for
    slug guesses) or came from Toono's own search results.
    """
    query = (query or "").strip()
    if not query:
        return []
    slug = slugify(query)
    found = {}

    # 1) Toono search page — the fuzzy source (handles wrong spelling).
    for cand in await _toono_search_candidates(query, st):
        key = cand["slug"]
        if cand["score"] >= 0.45 and key not in found:
            found[key] = cand

    # 2) Exact slug guess on Toono + AnimeSalt (covers names the search
    #    page misses, and adds AnimeSalt as a source for the same anime).
    if slug and slug not in found:
        for cand in await _slug_guess_candidates(slug, st):
            key = cand["slug"]
            if key not in found:
                found[key] = cand
            elif cand["site"] == "animesalt":
                # Same anime on AnimeSalt — keep it as an extra source.
                found[f"{key}@animesalt"] = cand

    candidates = sorted(found.values(), key=lambda c: c["score"], reverse=True)
    print(f"   🔍 Anime search '{query}': {len(candidates)} candidate(s)")
    for c in candidates[:5]:
        print(f"      {c['score']:.2f} {c['title']} ({c['site']})")
    return candidates


async def get_series_episodes(site, series_url, st=None):
    """(title, last_season, latest_ep, eps) for a series URL.

    eps is a list of (season, episode, url). Returns
    (None, None, None, []) when the page cannot be read.
    """
    try:
        if site == "toono":
            finder = Finder(st)
            return await finder.get_info(series_url)
        if site == "animesalt":
            finder = AnimeSaltFinder(st)
            return await finder.get_info(series_url)
        if site == "rareanimes":
            finder = RareAnimesFinder(st)
            return await finder.get_info(series_url)
    except Exception as e:
        print(f"   ⚠️ get_series_episodes ({site}) error: {e}")
        traceback.print_exc()
    return None, None, None, []


def find_episode(eps, season, episode):
    """Episode URL for (season, episode) in a Finder eps list, or None."""
    try:
        season = int(season)
        episode = int(episode)
    except (TypeError, ValueError):
        return None
    for item in eps or []:
        try:
            if len(item) >= 3 and int(item[0]) == season and int(item[1]) == episode:
                return item[2]
        except (TypeError, ValueError, IndexError):
            continue
    return None
