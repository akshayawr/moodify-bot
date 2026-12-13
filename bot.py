import os
import re
import html
import json
import random
import logging
from urllib.parse import quote

import anthropic
from dotenv import load_dotenv
from telegram import (
    ForceReply, Update, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, WebAppInfo
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

load_dotenv()

TELEGRAM_TOKEN    = os.getenv("TELEGRAM_TOKEN")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
MODEL             = "claude-sonnet-5-5"

# Vercel sets this variable to the project's live domain
SWIPE_URL = f"https://{os.getenv('VERCEL_PROJECT_PRODUCTION_URL') or 'moodify-bot.vercel.app'}/swipe/"

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logging.getLogger("httpx").setLevel(logging.WARNING)  # its logs include the bot token
logger = logging.getLogger(__name__)

# ─── Claude helper ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """You are Moodify, a friendly AI music bot on Telegram.

Your answer is shown as sections. Each section has a heading (start it with an emoji), text, and songs:
- text: plain sentences with no markdown. Use "" when the songs speak for themselves.
- songs: real, released songs only. Use [] when the section has none.
- Every song you recommend goes in a songs list, not only in text, because each one becomes a link to Spotify.
- title and artist: exactly as listed on Spotify, with nothing else added. note: one short sentence.

Make one section for each numbered point in the request, and give exactly as many songs as it asks for.
Settle on your picks before you write. If you aren't sure a song exists or who it's by, choose a different one.
Keep the whole answer under 2500 characters."""

def json_object(properties: dict) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }

_STRING = {"type": "string"}
SONG_SCHEMA = json_object({"title": _STRING, "artist": _STRING, "note": _STRING})
SECTION_SCHEMA = json_object({
    "heading": _STRING,
    "text": _STRING,
    "songs": {"type": "array", "items": SONG_SCHEMA},
})
ANSWER_SCHEMA = json_object({"sections": {"type": "array", "items": SECTION_SCHEMA}})

async def ask_claude_json(system: str, prompt: str, schema: dict) -> dict:
    # One client per call: on Vercel each request runs in its own event loop
    async with anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY) as claude:
        message = await claude.messages.create(
            model=MODEL,
            max_tokens=8000,  # includes thinking tokens
            system=system,
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": schema},
            },
            messages=[{"role": "user", "content": prompt}]
        )
    if message.stop_reason != "end_turn":
        raise RuntimeError(f"Claude stopped early (stop_reason={message.stop_reason})")
    # The reply can contain thinking blocks before the text, so pick out the text
    return json.loads("".join(block.text for block in message.content if block.type == "text"))

async def ask_claude(prompt: str) -> list:
    """Return the answer as a list of {heading, text, songs} sections."""
    sections = (await ask_claude_json(SYSTEM_PROMPT, prompt, ANSWER_SCHEMA))["sections"]
    if not sections:
        raise RuntimeError("Claude returned no sections")
    return sections

# ─── Keyboards ─────────────────────────────────────────────────────────────────

def main_menu_keyboard(update: Update):
    # Telegram only allows Mini App buttons in private chats
    swipe = [[InlineKeyboardButton("💚 Swipe Songs", web_app=WebAppInfo(SWIPE_URL))]]
    return InlineKeyboardMarkup((swipe if update.effective_chat.type == "private" else []) + [
        [
            InlineKeyboardButton("🎭 Mood",           callback_data="menu_mood"),
            InlineKeyboardButton("🎤 Artist",          callback_data="menu_artist"),
        ],
        [
            InlineKeyboardButton("🎵 Song Analysis",   callback_data="menu_song"),
            InlineKeyboardButton("🌍 Genre",           callback_data="menu_genre"),
        ],
        [
            InlineKeyboardButton("✨ Vibe Check",      callback_data="menu_vibe"),
            InlineKeyboardButton("🔍 Lyric Finder",    callback_data="menu_lyric"),
        ],
        [
            InlineKeyboardButton("🎵 Song of the Day", callback_data="menu_sotd"),
        ],
    ])

def result_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 More like this",      callback_data="again_more"),
            InlineKeyboardButton("🎲 Something different", callback_data="again_different"),
        ],
        [InlineKeyboardButton("🏠 Main Menu", callback_data="menu_main")],
    ])

# ─── Questions ─────────────────────────────────────────────────────────────────
# The bot keeps no memory between messages (Vercel doesn't keep it running), so
# each question is sent as a ForceReply and the mode is read back from the
# question the user replied to. Each first line must therefore be unique.

QUESTIONS = {
    "mood": "🎭 *Mood-based recommendations*\n\nHow are you feeling right now?\n\n_Examples: happy, sad, stressed, heartbroken, pumped up, can't sleep..._",
    "artist": "🎤 *Artist-based recommendations*\n\nWhich artist do you love?\n\n_Examples: Drake, Taylor Swift, BTS, Bad Bunny, Tame Impala..._",
    "song": "🎵 *Song analysis*\n\nWhich song do you want me to analyse?\n\n_Type the song name and artist, e.g. 'Blinding Lights by The Weeknd'_",
    "genre": "🌍 *Genre/Country explorer*\n\nWhat genre or country do you want to explore?\n\n_Examples: K-pop, Afrobeats, Brazilian funk, Jazz, Tamil pop..._",
    "vibe": "✨ *Vibe Check*\n\nDescribe any scenario, setting, or feeling.\n\n_Examples: late night drive, gym session, rainy Sunday, crying in the shower, studying at 2am..._",
    "lyric": "🔍 *Lyric Finder*\n\nType any lyrics you remember — even just a rough idea.\n\n_Examples: 'something about dancing in the rain and letting go'_",
}

def language_question(mood: str) -> str:
    return (
        f"Got it — you're feeling {mood} 🎭\n\n"
        "What language would you like the songs in?\n\n"
        "e.g: English, Korean, Spanish, Tamil, Hindi, Any..."
    )

LANGUAGE_QUESTION = re.compile(
    r"Got it — you're feeling (.*) 🎭\n\nWhat language would you like", re.DOTALL
)

def get_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Return (mode, mood) based on the bot question this message replies to."""
    question = update.message.reply_to_message
    if not (question and question.text and question.from_user
            and question.from_user.id == context.bot.id):
        return "auto", None
    match = LANGUAGE_QUESTION.match(question.text)
    if match:
        return "language", match.group(1)
    first_line = question.text.split("\n")[0]
    for mode, text in QUESTIONS.items():
        if first_line == text.split("\n")[0].replace("*", ""):
            return mode, None
    return "auto", None

async def ask_question(update: Update, mode: str):
    await update.effective_chat.send_message(
        QUESTIONS[mode], parse_mode="Markdown", reply_markup=ForceReply()
    )

# ─── Answers ───────────────────────────────────────────────────────────────────

def format_song(song: dict, number: int = None) -> str:
    search = quote(f"{song['title']} {song['artist']}", safe="")
    line = (
        f'{f"{number}. " if number else ""}<a href="https://open.spotify.com/search/{search}">{html.escape(song["title"])}</a>'
        f' – {html.escape(song["artist"])}'
        f' (<a href="https://www.youtube.com/results?search_query={search}">YouTube</a>)'
    )
    return f"{line}\n{html.escape(song['note'])}" if song["note"] else line

def format_answer(title: str, sections: list) -> list:
    """Turn an answer into Telegram HTML messages, splitting only between blocks."""
    def letters(text):
        return re.sub(r"\W", "", text).lower()

    blocks = [f"<b>{html.escape(title)}</b>"]
    for section in sections:
        intro = []
        if letters(section["heading"]) != letters(title):  # don't show the title twice
            intro.append(f"<b>{html.escape(section['heading'])}</b>")
        if section["text"]:
            intro.append(html.escape(section["text"]))
        songs = section["songs"]
        numbered = len(songs) > 1
        songs = [format_song(song, i if numbered else None) for i, song in enumerate(songs, 1)]
        # Keep the heading attached to its first song
        first = "\n\n".join(part for part in ["\n".join(intro), *songs[:1]] if part)
        blocks += [block for block in [first, *songs[1:]] if block]

    def visible_length(text):  # Telegram's limit ignores tags and link addresses
        return len(html.unescape(re.sub(r"<[^>]+>", "", text)))

    messages = [blocks[0]]
    for block in blocks[1:]:
        joined = f"{messages[-1]}\n\n{block}"
        if visible_length(joined) <= 3500:
            messages[-1] = joined
        else:
            messages.append(block)
    return messages

async def answer(update: Update, title: str, prompt: str):
    """Ask Claude and send the result, or an apology if that fails."""
    chat = update.effective_chat
    try:
        await chat.send_action("typing")
        messages = format_answer(title, await ask_claude(prompt))
        for i, text in enumerate(messages):
            await chat.send_message(
                text,
                parse_mode="HTML",
                link_preview_options=LinkPreviewOptions(is_disabled=True),
                reply_markup=result_keyboard() if i == len(messages) - 1 else None,
            )
    except anthropic.APIError as e:
        logger.error(f"Anthropic API error: {e}")
        await chat.send_message("😕 Couldn't reach the music brain right now. Try again in a moment!")
    except Exception:
        logger.exception("Could not answer")
        await chat.send_message("😕 Something went wrong. Please try again!")

async def send_sotd(update: Update):
    await answer(update, "🎵 Song of the Day", build_sotd_prompt())

# ─── /start ────────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎶 *Welcome to Moodify!*\n\n"
        "Your personal AI music assistant. I can:\n"
        "• Recommend songs based on your mood\n"
        "• Find music similar to artists you love\n"
        "• Analyse any song's vibe and meaning\n"
        "• Explore any genre or country's music scene\n"
        "• Match songs to any vibe or scenario\n"
        "• Find a song from lyrics you half-remember\n"
        "• Drop a fresh Song of the Day\n"
        "• Learn your taste as you swipe on songs 💚\n\n"
        "Pick an option or just type anything:",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(update)
    )

# ─── /help ─────────────────────────────────────────────────────────────────────

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎶 *Moodify — Commands*\n\n"
        "*/mood* — Songs based on your mood\n"
        "*/artist* — Music like your favourite artist\n"
        "*/song* — Analyse a song's vibe and meaning\n"
        "*/genre* — Explore a genre or country\n"
        "*/vibe* — Songs for any scenario or setting\n"
        "*/lyric* — Find a song from lyrics\n"
        "*/sotd* — Song of the Day\n"
        "*/swipe* — Swipe on songs and find your taste\n"
        "*/guess* — Guess the song in 3 seconds\n"
        "*/battle* — Pick your champion song\n"
        "*/start* — Main menu",
        parse_mode="Markdown"
    )

# ─── Button callbacks ──────────────────────────────────────────────────────────

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data  = query.data

    if data == "menu_main":
        # A new message, so the songs above stay in the chat
        await update.effective_chat.send_message(
            "🎶 *Moodify* — What do you want to do?",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(update)
        )
    elif data == "menu_sotd":
        await send_sotd(update)
    elif data in ("again_more", "again_different"):
        # Telegram includes the message the button is on, so no memory is needed
        previous = getattr(query.message, "text", None)
        if not previous:
            await update.effective_chat.send_message(
                "That message is too old for me to read. Pick an option to start fresh:",
                reply_markup=main_menu_keyboard(update)
            )
            return
        if data == "again_more":
            await answer(update, "🔄 More like this", build_more_prompt(previous))
        else:
            await answer(update, "🎲 Something different", build_different_prompt(previous))
    elif data.removeprefix("menu_") in QUESTIONS:
        await ask_question(update, data.removeprefix("menu_"))

# ─── Command shortcuts ─────────────────────────────────────────────────────────

async def mood_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ask_question(update, "mood")

async def artist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ask_question(update, "artist")

async def song_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ask_question(update, "song")

async def genre_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ask_question(update, "genre")

async def vibe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ask_question(update, "vibe")

async def lyric_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await ask_question(update, "lyric")

async def sotd_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_sotd(update)

async def send_app_button(update: Update, context: ContextTypes.DEFAULT_TYPE,
                          text: str, button: str, query: str = ""):
    if update.effective_chat.type != "private":
        await update.message.reply_text(f"💚 That works in a private chat with me: t.me/{context.bot.username}")
        return
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton(button, web_app=WebAppInfo(SWIPE_URL + query))]
    ]))

async def swipe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_app_button(
        update, context,
        "💚 Swipe right on songs you love, left on ones you don't. I learn as you go.",
        "Start swiping"
    )

async def guess_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_app_button(
        update, context,
        "🎧 Three seconds of a song, four answers. How long can you keep the streak?",
        "Guess the Song", "?play=guess"
    )

async def battle_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await send_app_button(
        update, context,
        "🥊 Eight songs go in, one comes out as your champion.",
        "Start the battle", "?play=battle"
    )

# ─── Claude prompts ────────────────────────────────────────────────────────────

def build_mood_prompt(mood: str, language: str) -> str:
    lang = (
        f"Recommend songs in {language} only."
        if language.lower() not in ("any", "all", "no preference")
        else "Mix languages freely."
    )
    return f"""The user is feeling: "{mood}"
{lang}

Give them:
1. A short warm empathetic response to their mood (1-2 sentences)
2. 8 song recommendations matching this mood
3. 2-3 artists to explore for this mood"""

def build_artist_prompt(artist: str) -> str:
    return f"""The user loves: "{artist}"

Give them:
1. A 2-sentence description of what makes this artist special
2. Similar artists — 6 songs, one must-listen from each of 6 different artists, with a note on why the artist is similar
3. Deep cuts — 5 underrated songs by "{artist}" that true fans love"""

def build_song_prompt(song: str) -> str:
    return f"""Analyse this song: "{song}"

1. Overview — genre, era, artist background (3-4 sentences)
2. Mood and vibe — what emotions does it evoke
3. Themes and meaning — what it's really about
4. Notable musical elements — production, instruments, techniques
5. 6 similar songs they'll love"""

def build_genre_prompt(genre: str) -> str:
    return f"""Explore this genre/scene: "{genre}"

1. A short exciting intro (3-4 sentences)
2. Legends — 5 songs, one iconic song from each of 5 legendary artists
3. Right now — 5 songs, one hot song from each of 5 current artists
4. Starter playlist — 8 songs perfect for a first-timer, not repeating any above
5. One fun fact about this genre"""

def build_vibe_prompt(vibe: str) -> str:
    return f"""The user's vibe or scenario: "{vibe}"

Give them:
1. One sentence capturing the vibe perfectly
2. 10 songs that perfectly soundtrack this scenario
3. A creative playlist name for this vibe"""

def build_lyric_prompt(lyrics: str) -> str:
    return f"""The user is trying to find a song. Here's what they remember:
"{lyrics}"

1. Your best guess at the song — be confident if sure, give 2-3 options if unsure
2. A brief explanation of why you think it's that song
3. 4 similar songs they might also like

If you genuinely can't identify it, suggest they try Shazam or Google the lyrics."""

def build_sotd_prompt() -> str:
    genre = random.choice([
        "indie pop", "R&B", "hip-hop", "electronic", "jazz", "soul",
        "alternative", "afrobeats", "k-pop", "latin pop", "folk", "funk"
    ])
    return f"""Pick ONE exceptional song as today's Song of the Day. Draw from the {genre} world but feel free to surprise.
Pick something fresh — not the most obvious overplayed choice.

Give:
1. The Song of the Day
2. Vibe — 2 sentences on the mood and feel
3. Why today — 1-2 sentences on why this song is worth listening to right now
4. One thing to listen out for — a specific detail that makes it special
5. 3 more songs in a similar vein"""

def build_more_prompt(previous: str) -> str:
    return f"""You sent the user this earlier:
<previous>
{previous}
</previous>

They want more like it. Give them 8 new songs with the same mood, style and language. Don't repeat any song from above."""

def build_different_prompt(previous: str) -> str:
    return f"""You sent the user this earlier:
<previous>
{previous}
</previous>

They want something different. Keep what they originally asked for, including any mood or language, but take it in a clearly different direction: other genres, eras or artists.
Start with one sentence on the new direction, then give them 8 songs. Don't repeat any song or artist from above."""

def build_auto_prompt(user_input: str) -> str:
    return f"""The user sent: "{user_input}"

Figure out what they want (mood rec, artist rec, song analysis, genre, vibe match, or lyric identification) and respond with great music."""

# ─── Handle text messages ──────────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip()[:500]
    mode, mood = get_mode(update, context)

    if mode == "mood":
        await update.message.reply_text(language_question(user_input), reply_markup=ForceReply())
        return

    # The title repeats the request, which is how the "again" buttons know what it was
    if mode == "language":
        title, prompt = f"🎭 {mood} · {user_input}", build_mood_prompt(mood, user_input)
    elif mode == "artist":
        title, prompt = f"🎤 {user_input}", build_artist_prompt(user_input)
    elif mode == "song":
        title, prompt = f"🎵 {user_input}", build_song_prompt(user_input)
    elif mode == "genre":
        title, prompt = f"🌍 {user_input}", build_genre_prompt(user_input)
    elif mode == "vibe":
        title, prompt = f"✨ {user_input}", build_vibe_prompt(user_input)
    elif mode == "lyric":
        title, prompt = f"🔍 {user_input}", build_lyric_prompt(user_input)
    else:
        title, prompt = f"🎶 {user_input}", build_auto_prompt(user_input)

    await answer(update, title, prompt)

# ─── Main ──────────────────────────────────────────────────────────────────────

def build_app() -> Application:
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start",  start))
    app.add_handler(CommandHandler("help",   help_command))
    app.add_handler(CommandHandler("mood",   mood_command))
    app.add_handler(CommandHandler("artist", artist_command))
    app.add_handler(CommandHandler("song",   song_command))
    app.add_handler(CommandHandler("genre",  genre_command))
    app.add_handler(CommandHandler("vibe",   vibe_command))
    app.add_handler(CommandHandler("lyric",  lyric_command))
    app.add_handler(CommandHandler("sotd",   sotd_command))
    app.add_handler(CommandHandler("swipe",  swipe_command))
    app.add_handler(CommandHandler("guess",  guess_command))
    app.add_handler(CommandHandler("battle", battle_command))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    return app

def main():
    """Run locally with polling. This turns off the Vercel webhook (see README)."""
    app = build_app()
    logger.info("🎶 Moodify Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
