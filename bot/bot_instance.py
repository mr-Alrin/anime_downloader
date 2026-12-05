



from pyrogram import Client
from bot.config import API_ID, API_HASH, BOT_TOKEN, BASE_DIR

bot = Client(
    "animebot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    sleep_threshold=60,
    workdir=BASE_DIR
)
