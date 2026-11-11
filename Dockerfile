FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir google-cloud-storage pillow
WORKDIR /app
COPY avatar.py bot.py create_playlist.py storage.py webhook.py yoto_auth.py yoto_upload.py ./
CMD ["python3", "-u", "webhook.py"]
