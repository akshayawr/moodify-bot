import os
import secrets
import logging
import anthropic
import pg8000.native
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

load_dotenv()

TELEGRAM_TOKEN    = os.getenv("TELEGRAM_TOKEN")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
DATABASE_URL      = os.getenv("DATABASE_URL")

claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ─── Supabase / Postgres setup ─────────────────────────────────────────────────

def get_conn():
    import urllib.parse as urlparse
    url = urlparse.urlparse(DATABASE_URL)
    return pg8000.native.Connection(
        host=url.hostname,
        port=url.port or 5432,
        database=url.path[1:],
        user=url.username,
        password=url.password,
        ssl_context=True
    )

def init_db():
    conn = get_conn()
    conn.run("""
        CREATE TABLE IF NOT EXISTS compatibility_sessions (
            code TEXT PRIMARY KEY,
            user_a_id BIGINT,
            user_a_name TEXT,
            user_a_artists TEXT,
            user_a_songs TEXT,
            user_a_genres TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

def save_session(code, user_id, name, artists, songs, genres):
    conn = get_conn()
    conn.run(
        """INSERT INTO compatibility_sessions
           (code, user_a_id, user_a_name, user_a_artists, user_a_songs, user_a_genres)
           VALUES (:1, :2, :3, :4, :5, :6)
           ON CONFLICT (code) DO UPDATE SET
           user_a_id=EXCLUDED.user_a_id, user_a_name=EXCLUDED.user_a_name,
           user_a_artists=EXCLUDED.user_a_artists, user_a_songs=EXCLUDED.user_a_songs,
           user_a_genres=EXCLUDED.user_a_genres""",
        code, user_id, name, artists, songs, genres
    )

def get_session(code):
    conn = get_conn()
    result = conn.run(
        "SELECT user_a_id, user_a_name, user_a_artists, user_a_songs, user_a_genres FROM compatibility_sessions WHERE code = %s",
        code
    )
    return result[0] if result else None

def delete_session(code):
    conn = get_conn()
    conn.cursor().execute("DELETE FROM compatibility_sessions WHERE code = %s", (code,))
    conn.commit()

# ─── Claude helper ─────────────────────────────────────────────────────────────

def ask_claude(prompt: str) -> str:
    message = claude.messages.create(
        model="claude-sonnet-4-5-20250929",
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text

# ─── Keyboards ─────────────────────────────────────────────────────────────────

def main_menu_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎭 Mood",             callback_data="menu_mood"),
            InlineKeyboardButton("🎤 Artist",            callback_data="menu_artist"),
        ],
        [
            InlineKeyboardButton("🎵 Song Analysis",     callback_data="menu_song"),
            InlineKeyboardButton("🌍 Genre",             callback_data="menu_genre"),
        ],
        [
            InlineKeyboardButton("✨ Vibe Check",        callback_data="menu_vibe"),
            InlineKeyboardButton("🔍 Lyric Finder",      callback_data="menu_lyric"),
        ],
        [
            InlineKeyboardButton("🎵 Song of the Day",   callback_data="menu_sotd"),
            InlineKeyboardButton("🎯 Compatibility",     callback_data="menu_compat"),
        ],
    ])

def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏠 Main Menu", callback_data="menu_main")]
    ])

# ─── Send helper ───────────────────────────────────────────────────────────────

async def send_response(update: Update, text: str, reply_markup=None):
    chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
    for i, chunk in enumerate(chunks):
        markup = reply_markup if i == len(chunks) - 1 else None
        try:
            await update.message.reply_text(chunk, parse_mode="Markdown", reply_markup=markup)
        except Exception:
            await update.message.reply_text(chunk, reply_markup=markup)

# ─── /start ────────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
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
        "• Check your music compatibility with a friend 🎯\n\n"
        "Pick an option or just type anything:",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard()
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
        "*/compatibility* — Check music compatibility with a friend\n"
        "*/start* — Main menu",
        parse_mode="Markdown"
    )

# ─── Button callbacks ──────────────────────────────────────────────────────────

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data  = query.data

    if data == "menu_main":
        context.user_data.clear()
        await query.edit_message_text(
            "🎶 *Moodify* — What do you want to do?",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard()
        )
        return

    menu_config = {
        "menu_mood": {
            "mode": "mood_waiting_mood",
            "text": "🎭 *Mood-based recommendations*\n\nHow are you feeling right now?\n\n_Examples: happy, sad, stressed, heartbroken, pumped up, can't sleep..._",
        },
        "menu_artist": {
            "mode": "artist",
            "text": "🎤 *Artist-based recommendations*\n\nWhich artist do you love?\n\n_Examples: Drake, Taylor Swift, BTS, Bad Bunny, Tame Impala..._",
        },
        "menu_song": {
            "mode": "song",
            "text": "🎵 *Song analysis*\n\nWhich song do you want me to analyse?\n\n_Type the song name and artist, e.g. 'Blinding Lights by The Weeknd'_",
        },
        "menu_genre": {
            "mode": "genre",
            "text": "🌍 *Genre/Country explorer*\n\nWhat genre or country do you want to explore?\n\n_Examples: K-pop, Afrobeats, Brazilian funk, Jazz, Tamil pop..._",
        },
        "menu_vibe": {
            "mode": "vibe",
            "text": "✨ *Vibe Check*\n\nDescribe any scenario, setting, or feeling.\n\n_Examples: late night drive, gym session, rainy Sunday, crying in the shower, studying at 2am..._",
        },
        "menu_lyric": {
            "mode": "lyric",
            "text": "🔍 *Lyric Finder*\n\nType any lyrics you remember — even just a rough idea.\n\n_Examples: 'something about dancing in the rain and letting go'_",
        },
        "menu_compat": {
            "mode": "compat_start",
            "text": (
                "🎯 *Music Compatibility*\n\n"
                "Find out how compatible your music taste is with a friend!\n\n"
                "Are you *starting* a new session or *joining* a friend's?\n\n"
                "_Type_ *new* _to start, or enter your friend's code to join._"
            ),
        },
    }

    if data in menu_config:
        config = menu_config[data]
        context.user_data.clear()
        context.user_data["mode"] = config["mode"]
        await query.edit_message_text(config["text"], parse_mode="Markdown")
        return

    if data == "menu_sotd":
        context.user_data.clear()
        await query.edit_message_text("🎵 Finding today's perfect song for you...")
        try:
            response = ask_claude(build_sotd_prompt())
            await query.edit_message_text(
                response,
                parse_mode="Markdown",
                reply_markup=back_keyboard()
            )
        except Exception as e:
            logger.error(f"SOTD error: {e}")
            await query.edit_message_text("😕 Something went wrong. Try again!", reply_markup=back_keyboard())

# ─── Command shortcuts ─────────────────────────────────────────────────────────

async def mood_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["mode"] = "mood_waiting_mood"
    await update.message.reply_text(
        "🎭 How are you feeling right now?\n\n_Examples: happy, sad, stressed, heartbroken, pumped up..._",
        parse_mode="Markdown"
    )

async def artist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["mode"] = "artist"
    await update.message.reply_text(
        "🎤 Which artist do you love?\n\n_Examples: Drake, Taylor Swift, BTS, Bad Bunny..._",
        parse_mode="Markdown"
    )

async def song_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["mode"] = "song"
    await update.message.reply_text(
        "🎵 Which song do you want me to analyse?\n\n_Type the song name and artist_",
        parse_mode="Markdown"
    )

async def genre_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["mode"] = "genre"
    await update.message.reply_text(
        "🌍 What genre or country do you want to explore?\n\n_Examples: K-pop, Afrobeats, Jazz..._",
        parse_mode="Markdown"
    )

async def vibe_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["mode"] = "vibe"
    await update.message.reply_text(
        "✨ *Vibe Check*\n\nDescribe any scenario or setting:\n\n_Examples: late night drive, gym, rainy Sunday, studying at 2am..._",
        parse_mode="Markdown"
    )

async def lyric_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["mode"] = "lyric"
    await update.message.reply_text(
        "🔍 *Lyric Finder*\n\nPaste any lyrics you remember — even a rough idea works!\n\n_Examples: 'something about dancing in the rain'_",
        parse_mode="Markdown"
    )

async def sotd_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
    await update.message.reply_text("🎵 Finding today's perfect song for you...")
    try:
        response = ask_claude(build_sotd_prompt())
        await update.message.reply_text(response, parse_mode="Markdown", reply_markup=back_keyboard())
    except Exception as e:
        logger.error(f"SOTD error: {e}")
        await update.message.reply_text("😕 Something went wrong. Try again!")

async def compatibility_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    context.user_data["mode"] = "compat_start"
    await update.message.reply_text(
        "🎯 *Music Compatibility*\n\n"
        "Find out how compatible your music taste is with a friend!\n\n"
        "Type *new* to start a session, or enter your friend's code to join.",
        parse_mode="Markdown"
    )

# ─── Claude prompts ────────────────────────────────────────────────────────────

def build_mood_prompt(mood: str, language: str) -> str:
    lang = (
        f"Recommend songs in {language} only."
        if language.lower() not in ("any", "all", "no preference")
        else "Mix languages freely."
    )
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis. Keep responses clean and readable.

The user is feeling: "{mood}"
{lang}

Give them:
1. A short warm empathetic response (1-2 sentences)
2. 8 song recommendations — for each: Song Title - Artist Name, then one sentence on why it fits
3. 2-3 artists to explore for this mood"""

def build_artist_prompt(artist: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis. Keep responses clean.

The user loves: "{artist}"

Give them:
1. A 2-sentence description of what makes this artist special
2. 6 similar artists — name, one sentence why, one must-listen song
3. 5 deep cuts / underrated songs by "{artist}" that true fans love"""

def build_song_prompt(song: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis. Keep responses clean.

Analyse this song: "{song}"

1. Overview — genre, era, artist background (3-4 sentences)
2. Mood and vibe — what emotions does it evoke
3. Themes and meaning — what it's really about
4. Notable musical elements — production, instruments, techniques
5. 6 similar songs they'll love"""

def build_genre_prompt(genre: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis. Keep responses clean.

Explore: "{genre}"

1. A short exciting intro (3-4 sentences)
2. 5 legendary artists — each with one iconic song
3. 5 current artists — each with one hot song
4. A starter playlist of 8 songs
5. One fun fact about this genre"""

def build_vibe_prompt(vibe: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis. Keep responses clean.

The user's vibe: "{vibe}"

Give them:
1. One sentence capturing the vibe perfectly
2. 10 songs that perfectly soundtrack this — for each: Song Title - Artist Name, then one sentence why
3. A creative playlist name for this vibe"""

def build_lyric_prompt(lyrics: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis. Keep responses clean.

The user is trying to find a song. Here's what they remember:
"{lyrics}"

1. Your best guess — confident if sure, 2-3 options if unsure
2. Brief explanation of why you think it's that song
3. 4 similar songs they might also like

If you can't identify it, suggest Shazam or Googling the lyrics."""

def build_sotd_prompt() -> str:
    import random
    genre = random.choice([
        "indie pop", "R&B", "hip-hop", "electronic", "jazz", "soul",
        "alternative", "afrobeats", "k-pop", "latin pop", "folk", "funk"
    ])
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis. Keep responses clean.

Pick ONE exceptional song as today's Song of the Day from the {genre} world. Pick something fresh, not overplayed.

Give:
1. The Song of the Day — Song Title - Artist Name
2. Vibe — 2 sentences on the mood and feel
3. Why today — why this song is worth listening to right now
4. One thing to listen out for — a specific detail that makes it special
5. 3 more songs in a similar vein"""

def build_compatibility_prompt(
    name_a: str, artists_a: str, songs_a: str, genres_a: str,
    name_b: str, artists_b: str, songs_b: str, genres_b: str
) -> str:
    return f"""You are Moodify, a fun AI music bot on Telegram. Use emojis. Be fun, specific, and a little cheeky.

You're analysing the music compatibility between two people:

Person A ({name_a}):
- Favourite artists: {artists_a}
- Favourite songs: {songs_a}
- Favourite genres: {genres_a}

Person B ({name_b}):
- Favourite artists: {artists_b}
- Favourite songs: {songs_b}
- Favourite genres: {genres_b}

Give them:
1. 🎯 Compatibility Score — a percentage out of 100 (be specific, not just round numbers)
2. 🏷️ Compatibility Label — a fun creative label for their dynamic (e.g. "Musical Soulmates", "Respectfully Different", "One Aux Cord Away", "Chaotic Duo" — be creative!)
3. ✅ Where you match — what musical things they have in common (be specific)
4. ⚡ Where you clash — where their tastes differ (be honest and funny about it)
5. 🎵 5 songs they'd BOTH love — songs that meet in the middle of their tastes
6. 💬 Final verdict — one fun sentence summing up their musical relationship

Make it feel personal — reference their actual artists and songs. Make it screenshot-worthy!"""

# ─── Handle text messages ──────────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip()
    mode       = context.user_data.get("mode", "auto")
    uid        = update.effective_user.id
    name       = update.effective_user.first_name or "Someone"

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

    try:
        # ── Mood flow ──────────────────────────────────────────────────────────
        if mode == "mood_waiting_mood":
            context.user_data["mood"] = user_input
            context.user_data["mode"] = "mood_waiting_language"
            await update.message.reply_text(
                f"Got it — you're feeling {user_input} 🎭\n\n"
                "What language would you like the songs in?\n\n"
                "e.g: English, Korean, Spanish, Tamil, Hindi, Any..."
            )
            return

        elif mode == "mood_waiting_language":
            mood     = context.user_data.get("mood", "")
            language = user_input
            context.user_data.clear()
            prompt   = build_mood_prompt(mood, language)

        # ── Single step modes ──────────────────────────────────────────────────
        elif mode == "artist":
            context.user_data.clear()
            prompt = build_artist_prompt(user_input)

        elif mode == "song":
            context.user_data.clear()
            prompt = build_song_prompt(user_input)

        elif mode == "genre":
            context.user_data.clear()
            prompt = build_genre_prompt(user_input)

        elif mode == "vibe":
            context.user_data.clear()
            prompt = build_vibe_prompt(user_input)

        elif mode == "lyric":
            context.user_data.clear()
            await update.message.reply_text("🎤 Let me think about that...")
            await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")
            prompt = build_lyric_prompt(user_input)

        # ── Compatibility flow ─────────────────────────────────────────────────
        elif mode == "compat_start":
            if user_input.lower() == "new":
                # Person A — generate a code and ask for their taste
                code = "MOODIFY-" + secrets.token_hex(3).upper()
                context.user_data["compat_code"] = code
                context.user_data["compat_name"] = name
                context.user_data["mode"] = "compat_a_artists"
                await update.message.reply_text(
                    f"🎯 Your session code is:\n\n"
                    f"*{code}*\n\n"
                    f"Send this to your friend — they enter it to join.\n\n"
                    f"Now let's get your music taste! Drop your 3 favourite artists:",
                    parse_mode="Markdown"
                )
            else:
                # Person B — joining with a code
                code = user_input.strip().upper()
                session = get_session(code)
                if not session:
                    await update.message.reply_text(
                        "❌ That code doesn't exist or has expired. Ask your friend to generate a new one!"
                    )
                    return
                context.user_data["compat_code"]     = code
                context.user_data["compat_name"]     = name
                context.user_data["compat_a_id"]     = session[0]
                context.user_data["compat_a_name"]   = session[1]
                context.user_data["compat_a_artists"] = session[2]
                context.user_data["compat_a_songs"]  = session[3]
                context.user_data["compat_a_genres"] = session[4]
                context.user_data["mode"] = "compat_b_artists"
                await update.message.reply_text(
                    f"🎯 Joining {session[1]}'s session!\n\n"
                    f"Now let's get your music taste. Drop your 3 favourite artists:",
                )
            return

        elif mode == "compat_a_artists":
            context.user_data["compat_artists"] = user_input
            context.user_data["mode"] = "compat_a_songs"
            await update.message.reply_text("🎵 Nice! Now drop 3 songs you're obsessed with right now:")
            return

        elif mode == "compat_a_songs":
            context.user_data["compat_songs"] = user_input
            context.user_data["mode"] = "compat_a_genres"
            await update.message.reply_text("🌍 Last one — what genres do you love? (e.g. R&B, indie, hip-hop, k-pop...)")
            return

        elif mode == "compat_a_genres":
            # Save Person A to DB and wait for Person B
            code    = context.user_data["compat_code"]
            artists = context.user_data["compat_artists"]
            songs   = context.user_data["compat_songs"]
            genres  = user_input
            save_session(code, uid, name, artists, songs, genres)
            context.user_data.clear()
            await update.message.reply_text(
                f"✅ You're all set! Waiting for your friend to join with code:\n\n"
                f"*{code}*\n\n"
                f"Tell them to tap 🎯 Compatibility and enter the code!",
                parse_mode="Markdown",
                reply_markup=main_menu_keyboard()
            )
            return

        elif mode == "compat_b_artists":
            context.user_data["compat_b_artists"] = user_input
            context.user_data["mode"] = "compat_b_songs"
            await update.message.reply_text("🎵 Nice! Now drop 3 songs you're obsessed with right now:")
            return

        elif mode == "compat_b_songs":
            context.user_data["compat_b_songs"] = user_input
            context.user_data["mode"] = "compat_b_genres"
            await update.message.reply_text("🌍 Last one — what genres do you love? (e.g. R&B, indie, hip-hop, k-pop...)")
            return

        elif mode == "compat_b_genres":
            # We have everything — run the compatibility check
            code       = context.user_data["compat_code"]
            name_a     = context.user_data["compat_a_name"]
            artists_a  = context.user_data["compat_a_artists"]
            songs_a    = context.user_data["compat_a_songs"]
            genres_a   = context.user_data["compat_a_genres"]
            name_b     = context.user_data["compat_name"]
            artists_b  = context.user_data["compat_b_artists"]
            songs_b    = context.user_data["compat_b_songs"]
            genres_b   = user_input

            a_id = context.user_data.get("compat_a_id")
            context.user_data.clear()
            delete_session(code)

            await update.message.reply_text("🎯 Calculating your music compatibility... 🎵")
            await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

            prompt   = build_compatibility_prompt(name_a, artists_a, songs_a, genres_a, name_b, artists_b, songs_b, genres_b)
            response = ask_claude(prompt)
            await send_response(update, response, reply_markup=main_menu_keyboard())

            # Also notify Person A with the result
            if a_id:
                try:
                    await context.bot.send_message(
                        chat_id=a_id,
                        text=f"🎯 {name_b} just completed your compatibility check!\n\n" + response,
                        parse_mode="Markdown"
                    )
                except Exception:
                    pass
            return

        # ── Auto detect ────────────────────────────────────────────────────────
        else:
            prompt = (
                "You are Moodify, a friendly AI music bot on Telegram. Use emojis.\n\n"
                f'The user sent: "{user_input}"\n\n'
                "Figure out what they want (mood rec, artist rec, song analysis, genre, "
                "vibe match, or lyric identification) and respond with great music."
            )

        response = ask_claude(prompt)
        await send_response(update, response, reply_markup=main_menu_keyboard())

    except anthropic.APIStatusError as e:
        logger.error(f"Anthropic API error: {e}")
        await update.message.reply_text("😕 Couldn't reach the music brain right now. Try again in a moment!")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        await update.message.reply_text("😕 Something went wrong. Please try again!")

# ─── Main ──────────────────────────────────────────────────────────────────────

def main():
    init_db()

    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start",         start))
    app.add_handler(CommandHandler("help",          help_command))
    app.add_handler(CommandHandler("mood",          mood_command))
    app.add_handler(CommandHandler("artist",        artist_command))
    app.add_handler(CommandHandler("song",          song_command))
    app.add_handler(CommandHandler("genre",         genre_command))
    app.add_handler(CommandHandler("vibe",          vibe_command))
    app.add_handler(CommandHandler("lyric",         lyric_command))
    app.add_handler(CommandHandler("sotd",          sotd_command))
    app.add_handler(CommandHandler("compatibility", compatibility_command))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("🎶 Moodify Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
