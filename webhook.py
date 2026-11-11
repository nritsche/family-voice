"""Cloud Run entry point: Telegram pushes each update here instead of bot.py polling for it.

Usage (Cloud Run sets PORT): python3 webhook.py
Needs TELEGRAM_BOT_TOKEN, WEBHOOK_SECRET and STATE_BUCKET in the environment.
Rejects requests without Telegram's secret header, and skips updates it has already handled,
since Telegram re-sends an update if it doesn't get a 200 back in time.
Run with max-instances=1 and concurrency=1 so two notes never refresh the Yoto sign-in at once.
"""
import hmac
import http.server
import json
import os

import bot
from storage import load_json, save_json

SECRET = os.environ["WEBHOOK_SECRET"]
os.makedirs(bot.AUDIO_DIR, exist_ok=True)  # the container starts with no audio folder


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if not hmac.compare_digest(self.headers.get("X-Telegram-Bot-Api-Secret-Token", ""), SECRET):
            self.send_response(403)
            self.end_headers()
            return
        update = json.loads(body)
        state = load_json("state.json", {"last_update_id": 0})
        if update["update_id"] <= state["last_update_id"]:
            bot.log(f"skipped repeat update {update['update_id']}")
        else:
            try:
                if "message" in update:
                    bot.handle(update["message"])
                elif "callback_query" in update:  # a tap on an /icon button
                    bot.handle_callback(update["callback_query"])
            except Exception as e:  # one bad message shouldn't make Telegram retry forever
                bot.log(f"error handling update {update['update_id']}: {e!r}")
            save_json("state.json", {"last_update_id": update["update_id"]})
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        # Health check, so a browser visit to the URL shows it's up without revealing anything.
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    bot.log("Webhook listening")
    http.server.HTTPServer(("", int(os.environ.get("PORT", 8080))), Handler).serve_forever()
