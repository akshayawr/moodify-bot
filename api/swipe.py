"""Backend for the swipe Mini App (public/swipe/index.html)."""
import asyncio
import base64
import hashlib
import hmac
import html
import json
import os
import random
import re
import sys
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qsl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import anthropic
from telegram import Bot, LinkPreviewOptions

import bot

# Made by build_library.py. Every song comes with its preview and cover, so the app
# never has to search Apple while someone is swiping.
with open(os.path.join(ROOT, "library", "songs.json"), encoding="utf-8") as file:
    LIBRARY = json.load(file)

BY_ID = {song["id"]: song for song in LIBRARY}

with open(os.path.join(ROOT, "library", "artists.json"), encoding="utf-8") as file:
    FAVOURITES = re.compile("|".join(rf"\b{re.escape(name)}(?!\w)" for name in json.load(file)), re.I)
# Songs people are likely to recognise, for the games
FAMOUS = [song for song in LIBRARY if FAVOURITES.search(song["artist"])]

MAX_BODY = 50_000
MAX_CARD = 2_000_000  # a card is an image, so it gets more room
MAX_AGE = 24 * 60 * 60  # seconds a Telegram login stays valid

SYSTEM_PROMPT = """You are Moodify, a music bot with sharp taste. You run an app where people swipe right on songs they like and left on ones they don't.
Write like a friend with great taste: specific, warm, no hype words, no emojis."""

DECK_SCHEMA = bot.json_object({"songs": {"type": "array", "items": bot.json_object({
    "number": {"type": "integer"},
    "note": {"type": "string"},
})}})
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


MOOD_GENRES = {
    "k-pop": ["K-Pop"],
    "tamil hits": ["Tamil"],
    "late night drive": ["Electronic", "Alternative", "R&B/Soul", "Dance"],
    "gym": ["Hip-Hop/Rap", "Dance", "Rock", "Electronic"],
    "heartbreak": ["R&B/Soul", "Singer/Songwriter", "Pop", "Alternative"],
    "chill study": ["R&B/Soul", "Alternative", "Jazz", "Singer/Songwriter", "Electronic"],
}


def words(text: str) -> set:
    return set(re.findall(r"\w{3,}", text.lower())) - {"the", "and", "for", "with", "songs", "music", "hits"}


def shortlist(data: dict, vibe: str, size: int = 100) -> list:
    """Narrow the library to songs worth showing Claude, so it answers quickly and cheaply."""
    liked = clean_songs(data.get("liked"), 60)
    passed = clean_songs(data.get("passed"), 60)
    had = {int(i) for i in list(data.get("had") or [])[:2000]}
    had_titles = {song["title"].lower() for song in liked + passed}

    facts = {(song["title"], song["artist"]): song["genre"] for song in LIBRARY}
    likes = Counter(facts.get((s["title"], s["artist"])) for s in liked)
    passes = Counter(facts.get((s["title"], s["artist"])) for s in passed)
    liked_artists = {song["artist"] for song in liked}
    mood_genres = [genre.lower() for genre in MOOD_GENRES.get(vibe.lower(), [])]
    mood_words = words(vibe)

    def score(song):
        genre = song["genre"]
        taste = (likes[genre] - passes[genre]) / (likes[genre] + passes[genre] + 2)
        return (
            (4 if genre.lower() in mood_genres else 0)
            + (6 if mood_words & words(f"{genre} {song['artist']}") else 0)
            + 2 * taste
            + (1 if song["artist"] in liked_artists else 0)
            + random.random() * 3  # so it isn't the same list every time
        )

    fresh = [s for s in LIBRARY if s["id"] not in had and s["title"].lower() not in had_titles]
    fresh.sort(key=score, reverse=True)
    best, rest = fresh[:size * 3 // 4], fresh[size * 3 // 4:]
    return best + random.sample(rest, min(len(rest), size - len(best)))


def deck_prompt(data: dict, vibe: str, choices: list) -> str:
    def short(text):  # drop "(feat. ...)" and long artist lists to save tokens
        return re.sub(r"\s*[(\[].*?[)\]]", "", text)[:40] or text[:40]

    options = "\n".join(
        f"{i}. {short(s['title'])} by {short(s['artist'])} ({s['genre']}, {s['year']})"
        for i, s in enumerate(choices, 1)
    )
    return f"""Pick the next 10 songs for this person to swipe on, choosing only from this numbered list:

{options}

What they're in the mood for: "{vibe}"

Liked:
{listing(clean_songs(data.get("liked"), 40))}

Passed on:
{listing(clean_songs(data.get("passed"), 40))}

The mood comes first: only pick songs that really suit it. Within that, work out what the liked songs share that the passed ones don't (sound, era, language, energy) and lean into it. Make 8 of them close fits and 2 of them songs that stretch their taste. Use 10 different artists and put the best pick first.
number: the song's number in the list.
note: at most 12 words on why this song is for them. Mention a song they liked when there's a real connection. Don't say a pick is a stretch."""


def stream_deck(data: dict):
    """Yield each song as soon as Claude has picked it, so the first one shows quickly."""
    vibe = str(data.get("vibe") or "").strip()[:200] or "Surprise me"
    choices = shortlist(data, vibe)
    used = set()
    decoder = json.JSONDecoder()
    text, position = "", None
    with anthropic.Anthropic(api_key=bot.ANTHROPIC_API_KEY) as claude:
        with claude.messages.stream(
            model=bot.MODEL,
            max_tokens=4000,
            system=SYSTEM_PROMPT,
            thinking={"type": "between_tools"},  # no thinking up front: speed matters here
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": DECK_SCHEMA},
            },
            messages=[{"role": "user", "content": deck_prompt(data, vibe, choices)}],
        ) as stream:
            for piece in stream.text_stream:
                text += piece
                if position is None:
                    if "[" not in text:
                        continue
                    position = text.index("[") + 1
                while True:
                    start = text.find("{", position)
                    if start < 0:
                        break
                    try:
                        pick, position = decoder.raw_decode(text, start)
                    except ValueError:
                        break  # this song isn't finished yet
                    number = pick["number"]
                    if 1 <= number <= len(choices) and number not in used:
                        used.add(number)
                        yield {**choices[number - 1], "note": pick["note"]}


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


INDIAN = {"Tamil", "Bollywood", "Telugu", "Malayalam", "Kannada", "Punjabi", "Indian", "Indian Pop", "Soundtrack", "Worldwide"}
GAME_GENRES = {"Tamil": {"Tamil"}, "Bollywood": {"Bollywood"}, "K-pop": {"K-Pop"}}


def game_pool(category: str, liked: list) -> list:
    if category == "Songs I loved":
        return [BY_ID[i] for i in liked if i in BY_ID]
    if category in GAME_GENRES:
        return [song for song in FAMOUS if song["genre"] in GAME_GENRES[category]]
    return [song for song in FAMOUS if song["genre"] not in INDIAN | {"K-Pop"}]


def ids(values) -> list:
    return [int(value) for value in list(values or [])[:2000]]


def make_rounds(data: dict, count: int = 10) -> dict:
    """Guess the Song: each round has one song and three believable wrong answers."""
    played = set(ids(data.get("had")))
    pool = game_pool(str(data.get("category")), ids(data.get("liked_ids")))
    fresh = [song for song in pool if song["id"] not in played]
    if len(fresh) < count:
        fresh = pool  # everything has been played, so start again
    rounds = []
    for song in random.sample(fresh, min(count, len(fresh))):
        # Wrong answers come from the same genre, each by a different artist
        others = [s for s in FAMOUS if s["genre"] == song["genre"]]
        random.shuffle(others)
        options = [song]
        for other in others + random.sample(FAMOUS, 50):
            if len(options) == 4:
                break
            if all(other["title"] != o["title"] and other["artist"] != o["artist"] for o in options):
                options.append(other)
        random.shuffle(options)
        rounds.append({
            "song": song,
            "options": [{"id": o["id"], "title": o["title"], "artist": o["artist"]} for o in options],
        })
    return {"rounds": rounds}


def make_battle(data: dict, size: int = 8) -> dict:
    """Song Battle: eight songs, from the ones they loved first, then well-known ones."""
    loved = [BY_ID[i] for i in dict.fromkeys(ids(data.get("liked_ids"))) if i in BY_ID]
    songs = random.sample(loved, min(size, len(loved)))
    genres = {song["genre"] for song in loved}
    extras = [s for s in FAMOUS if s not in loved and (s["genre"] in genres or not genres)]
    random.shuffle(extras)
    for extra in extras + random.sample(FAMOUS, 50):
        if len(songs) == size:
            break
        if all(extra["artist"] != s["artist"] and extra["id"] != s["id"] for s in songs):
            songs.append(extra)
    random.shuffle(songs)
    return {"songs": songs, "loved": min(size, len(loved))}


async def send_card(data: dict, user: dict) -> dict:
    """Send someone the card their phone just drew, so they can save or forward it."""
    image = base64.b64decode(str(data.get("image", "")), validate=True)
    if not image.startswith(b"\xff\xd8\xff"):
        raise ValueError("Not a JPEG")
    async with Bot(bot.TELEGRAM_TOKEN) as telegram:
        me = await telegram.get_me()
        await telegram.send_photo(user["id"], image, caption=f"Made with Moodify 💚 t.me/{me.username}")
    return {"sent": True}


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        if length > MAX_CARD:
            return self.respond(413, {"error": "too large"})
        try:
            data = json.loads(self.rfile.read(length))
            user = telegram_user(str(data.get("initData", "")))
        except (ValueError, AttributeError):
            return self.respond(400, {"error": "bad request"})
        if not user:
            return self.respond(401, {"error": "open this from Telegram"})
        if length > MAX_BODY and data.get("action") != "card":
            return self.respond(413, {"error": "too large"})
        started = False
        try:
            action = data.get("action")
            if action == "taste":
                return self.respond(200, asyncio.run(make_taste(data, user)))
            if action == "guess":
                return self.respond(200, make_rounds(data))
            if action == "battle":
                return self.respond(200, make_battle(data))
            if action == "card":
                return self.respond(200, asyncio.run(send_card(data, user)))
            for song in stream_deck(data):  # one song per line
                if not started:
                    started = True
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.send_header("Cache-Control", "no-store, no-transform")
                    self.end_headers()
                self.wfile.write(json.dumps(song).encode() + b"\n")
                self.wfile.flush()
            if not started:
                raise RuntimeError("Claude returned no songs")
        except (BrokenPipeError, ConnectionResetError):
            pass  # the app was closed
        except Exception:
            bot.logger.exception("Swipe request failed")
            if not started:
                self.respond(500, {"error": "something went wrong"})

    def respond(self, status: int, body: dict):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())
