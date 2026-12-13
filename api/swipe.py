"""Backend for the swipe Mini App (public/swipe/index.html)."""
import asyncio
import hashlib
import hmac
import html
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qsl

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from telegram import Bot, LinkPreviewOptions

import bot

MAX_BODY = 50_000
MAX_AGE = 24 * 60 * 60  # seconds a Telegram login stays valid

SYSTEM_PROMPT = """You are Moodify, a music bot with sharp taste. You run an app where people swipe right on songs they like and left on ones they don't.
Only use real, released songs. If you aren't sure a song exists or who it's by, choose a different one.
Write like a friend with great taste: specific, warm, no hype words, no emojis."""

DECK_SCHEMA = bot.json_object({"songs": {"type": "array", "items": bot.SONG_SCHEMA}})
TASTE_SCHEMA = bot.json_object({
    "name": {"type": "string"},
    "description": {"type": "string"},
    "traits": {"type": "array", "items": {"type": "string"}},
})


def telegram_user(init_data: str):
    """Return the Telegram user who opened the app, or None if the login isn't genuine."""
    fields = dict(parse_qsl(init_data, keep_blank_values=True))
    received = fields.pop("hash", "")
    check = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    key = hmac.new(b"WebAppData", bot.TELEGRAM_TOKEN.encode(), hashlib.sha256).digest()
    expected = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(received.encode(), expected.encode()):
        return None
    if time.time() - int(fields.get("auth_date", 0)) > MAX_AGE:
        return None
    return json.loads(fields.get("user", "null"))


def clean_songs(songs, limit: int) -> list:
    """Keep the most recent songs, trimmed, whatever the browser sent."""
    return [
        {"title": str(song["title"])[:120], "artist": str(song["artist"])[:120], "note": ""}
        for song in list(songs or [])[-limit:]
    ]


def listing(songs: list) -> str:
    return "\n".join(f"- {song['title']} by {song['artist']}" for song in songs) or "(none yet)"


async def make_deck(data: dict) -> dict:
    vibe = str(data.get("vibe") or "").strip()[:200] or "Surprise me"
    prompt = f"""Pick the next 8 songs for this person to swipe on.

What they're in the mood for: "{vibe}"

Liked:
{listing(clean_songs(data.get("liked"), 40))}

Passed on:
{listing(clean_songs(data.get("passed"), 40))}

Already shown, never repeat these:
{listing(clean_songs(data.get("seen"), 100))}

Work out what the liked songs share that the passed ones don't (sound, era, language, energy) and lean into it, while staying true to the mood. Make 6 of them close fits and 2 of them wildcards that stretch their taste. Use 8 different artists.
title and artist: exactly as listed on Apple Music, with nothing added.
note: at most 12 words on why this song is for them. Mention a song they liked when there's a real connection. Don't label wildcards as wildcards."""
    return await bot.ask_claude_json(SYSTEM_PROMPT, prompt, DECK_SCHEMA)


async def make_taste(data: dict, user: dict) -> dict:
    liked = clean_songs(data.get("liked"), 40)
    if not liked:
        raise ValueError("No liked songs")
    prompt = f"""Describe this person's music taste from their swipes.

Liked:
{listing(liked)}

Passed on:
{listing(clean_songs(data.get("passed"), 40))}

name: a 2-3 word title for their taste that they'd want to show a friend, like "Midnight Romantic".
description: 2 sentences, at most 40 words, speaking to them as "you". Notice something true and slightly surprising about the pattern.
traits: exactly 3 traits, at most 3 words each."""
    taste = await bot.ask_claude_json(SYSTEM_PROMPT, prompt, TASTE_SCHEMA)

    songs = "\n".join(bot.format_song(song, i) for i, song in enumerate(liked[-25:], 1))
    text = (
        f"💚 <b>Your taste: {html.escape(taste['name'])}</b>\n"
        f"{html.escape(taste['description'])}\n\n<b>Songs you liked</b>\n{songs}"
    )
    try:
        async with Bot(bot.TELEGRAM_TOKEN) as telegram:
            await telegram.send_message(
                user["id"], text, parse_mode="HTML",
                link_preview_options=LinkPreviewOptions(is_disabled=True),
                reply_markup=bot.result_keyboard(),
            )
        taste["sent"] = True
    except Exception:
        bot.logger.exception("Could not send the playlist")
        taste["sent"] = False
    return taste


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > MAX_BODY:
            return self.respond(413, {"error": "too large"})
        try:
            data = json.loads(self.rfile.read(length))
            user = telegram_user(str(data.get("initData", "")))
        except (ValueError, AttributeError):
            return self.respond(400, {"error": "bad request"})
        if not user:
            return self.respond(401, {"error": "open this from Telegram"})
        try:
            work = make_taste(data, user) if data.get("action") == "taste" else make_deck(data)
            self.respond(200, asyncio.run(work))
        except Exception:
            bot.logger.exception("Swipe request failed")
            self.respond(500, {"error": "something went wrong"})

    def respond(self, status: int, body: dict):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())
