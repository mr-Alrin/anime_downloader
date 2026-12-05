"""AnimeSalt end-to-end test - run on PC (MEGA reachable there).

Tests the fallback path the bot uses when Toono/Juicy fails:
  1) AnimeSalt episode page loads + download table parses
  2) trdownload links resolve to real MEGA file links
  3) MEGA download of one quality (720p) actually works

Usage (from the refactored folder, venv active):
    python test_animesalt.py [episode] [season]

Default: episode 215, season 10 (a Juicy-failed gap episode).
Season: Ep 208-221 = S10, Ep 222-225 = S11 (S10E01=197, S11E01=222).
The file downloads into ./animesalt_test/ - delete it after the test.
"""
import asyncio
import os
import sys

SLUG = "naruto-shippuden"


def season_for(episode):
    # S10: Ep 197-221, S11: Ep 222 onwards (S11E01=222, S11E19=240)
    return 10 if episode <= 221 else 11


async def main():
    episode = int(sys.argv[1]) if len(sys.argv) > 1 else 215
    season = int(sys.argv[2]) if len(sys.argv) > 2 else season_for(episode)

    from bot.services.scrapers import animesalt as salt

    ep_url = salt.episode_url(SLUG, season, episode)
    print(f"Episode URL: {ep_url}\n")

    # Step 1+2: resolve MEGA links
    print("Step 1: resolving MEGA links...")
    links = await salt.get_mega_links(ep_url)
    print(f"   MEGA links: {sorted(links) if links else 'NONE'}")
    if not links:
        print("FAIL: no MEGA links resolved (page/table/redirect problem)")
        return
    print("PASS: MEGA links resolved\n")

    # Step 3: download 720p (channel quality), else smallest offered
    quality = "720p" if "720p" in links else sorted(links)[0]
    dest = os.path.join(os.getcwd(), "animesalt_test")
    print(f"Step 2: downloading {quality} (this takes a few minutes)...")
    path = await salt.download_mega_file(links[quality], dest, timeout=1800)
    if path and os.path.exists(path):
        size_mb = os.path.getsize(path) / (1024 * 1024)
        print(f"PASS: downloaded {path} ({size_mb:.1f} MB)")
        print("\nAnimeSalt end-to-end: WORKING")
    else:
        print("FAIL: MEGA download produced no file (MEGA unreachable or link dead)")


if __name__ == "__main__":
    asyncio.run(main())
