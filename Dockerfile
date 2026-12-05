FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DEBIAN_FRONTEND=noninteractive \
    CHROME_BINARY=/usr/bin/chromium \
    CHROMEDRIVER_PATH=/usr/bin/chromedriver

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    aria2 \
    chromium \
    chromium-driver \
    ca-certificates \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/* \
    && chromium --version \
    && chromedriver --version

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
# mega.py is intentionally NOT in requirements.txt (it pins tenacity<6,
# broken on Python 3.11+). Install it without deps so the AnimeSalt
# fallback works on Railway/Render — without this line the bot starts
# fine but every AnimeSalt/MEGA download fails (lazy `from mega import Mega`).
RUN pip install --no-deps mega.py

COPY . .
RUN mkdir -p downloads thumbnails database workers backups

CMD ["python", "main.py"]
