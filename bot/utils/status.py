





import time

from bot.config import PROGRESS_UPDATE_INTERVAL
from bot.utils.font import font


class Status:
    def __init__(self, c, cid, msg=None):
        self.c, self.cid, self.msg = c, cid, msg
        self.last_update = 0

    async def create(self, t):
        try:
            self.msg = await self.c.send_message(self.cid, font(t))
        except:
            pass
        return self.msg

    async def update(self, t, force=False, parse_mode=None):
        now = time.time()
        if self.msg and (force or now - self.last_update >= PROGRESS_UPDATE_INTERVAL):
            try:
                await self.msg.edit_text(font(t), parse_mode=parse_mode)
                self.last_update = now
            except:
                pass

    async def update_dm(self, t, force=False, parse_mode=None):
        # DM-only update. On a plain Status this is the same as update();
        # the channel mirror overrides it so error/final texts never reach
        # the channel (7 Dec 2026: nothing the bot says may stay in a
        # channel — errors go to DM only).
        await self.update(t, force=force, parse_mode=parse_mode)

    async def send(self, t):
        try:
            return await self.c.send_message(self.cid, t)
        except:
            return None
