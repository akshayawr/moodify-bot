"""Vercel entry point: Telegram POSTs every update here."""
import asyncio
import hashlib
import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram import Update

import bot


def webhook_secret() -> str:
    """Secret Telegram sends with each update, so nobody else can call this URL."""
    return hmac.new(bot.TELEGRAM_TOKEN.encode(), b"moodify-webhook", hashlib.sha256).hexdigest()


async def process(data: dict):
    async with bot.build_app() as app:
        await app.process_update(Update.de_json(data, app.bot))


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        sent = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(sent.encode(), webhook_secret().encode()):
            return self.respond(401, "unauthorized")
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            asyncio.run(process(json.loads(body)))
        except Exception:
            # Still answer 200, otherwise Telegram keeps resending the same message
            bot.logger.exception("Failed to process update")
        self.respond(200, "ok")

    def do_GET(self):
        self.respond(200, "Moodify is running")

    def respond(self, status: int, text: str):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(text.encode())
