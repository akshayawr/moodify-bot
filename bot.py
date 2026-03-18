import os
import re
import logging
import anthropic
from urllib.parse import quote
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

load_dotenv()

TELEGRAM_TOKEN    = os.getenv("TELEGRAM_TOKEN")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# ─── YouTube Music link helper ─────────────────────────────────────────────────

def yt_music_link(title: str, artist: str) -> str:
    query = quote(f"{title} {artist}")
    return f"https://music.youtube.com/search?q={query}"

# ─── Claude helper ─────────────────────────────────────────────────────────────

def ask_claude(prompt: str) -> str:
    message = claude.messages.create(
        model="claude-sonnet-4-5-20250929",
        max_tokens=2048,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text

# ─── Inject YouTube Music links into Claude's response ────────────────────────

def inject_yt_links(text: str) -> str:
    """
    Finds lines formatted as '🎵 Song Title | Artist Name' and appends a YouTube Music link.
    """
    pattern = re.compile(r'🎵\s*(.+?)\s*\|\s*(.+?)(\s*)$', re.MULTILINE)
    def replacer(match):
        title  = match.group(1).strip()
        artist = match.group(2).strip()
        if "▶️" in match.group(0) or "http" in match.group(0):
            return match.group(0)
        link = yt_music_link(title, artist)
        return f"🎵 {title} | {artist} [▶️]({link})"
    return pattern.sub(replacer, text)

# ─── Keyboards ─────────────────────────────────────────────────────────────────

def main_menu_keyboard():
    return InlineKeyboardMarkup([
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

def back_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏠 Main Menu", callback_data="menu_main")]
    ])

# ─── Send helper ───────────────────────────────────────────────────────────────

async def send_response(update: Update, text: str, reply_markup=None):
    text = inject_yt_links(text)
    chunks = [text[i:i+4000] for i in range(0, len(text), 4000)]
    for i, chunk in enumerate(chunks):
        markup = reply_markup if i == len(chunks) - 1 else None
        try:
            await update.message.reply_text(
                chunk, parse_mode="Markdown",
                reply_markup=markup,
                disable_web_page_preview=True
            )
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
        "• Drop a fresh Song of the Day\n\n"
        "Every song comes with a YouTube Music link 🎵\n\n"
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
        "*/start* — Main menu\n\n"
        "Every recommendation includes a YouTube Music link! 🎵",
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
            "text": (
                "🎭 *Mood-based recommendations*\n\n"
                "How are you feeling right now?\n\n"
                "_Examples: happy, sad, stressed, heartbroken, pumped up, can't sleep..._"
            ),
        },
        "menu_artist": {
            "mode": "artist",
            "text": (
                "🎤 *Artist-based recommendations*\n\n"
                "Which artist do you love?\n\n"
                "_Examples: Drake, Taylor Swift, BTS, Bad Bunny, Tame Impala..._"
            ),
        },
        "menu_song": {
            "mode": "song",
            "text": (
                "🎵 *Song analysis*\n\n"
                "Which song do you want me to analyse?\n\n"
                "_Type the song name and artist, e.g. 'Blinding Lights by The Weeknd'_"
            ),
        },
        "menu_genre": {
            "mode": "genre",
            "text": (
                "🌍 *Genre/Country explorer*\n\n"
                "What genre or country do you want to explore?\n\n"
                "_Examples: K-pop, Afrobeats, Brazilian funk, Jazz, Tamil pop..._"
            ),
        },
        "menu_vibe": {
            "mode": "vibe",
            "text": (
                "✨ *Vibe Check*\n\n"
                "Describe any scenario, setting, or feeling and I'll find the perfect songs.\n\n"
                "_Examples: late night drive, gym session, rainy Sunday morning, "
                "crying in the shower, pre-game hype, studying at 2am..._"
            ),
        },
        "menu_lyric": {
            "mode": "lyric",
            "text": (
                "🔍 *Lyric Finder*\n\n"
                "Type any lyrics you remember — even just a rough idea of what the song sounds like.\n\n"
                "_Examples: 'something about dancing in the rain and letting go'_\n"
                "_or paste the actual lyrics: 'i keep running but i never get anywhere'_"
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
            response = inject_yt_links(response)
            await query.edit_message_text(
                response,
                parse_mode="Markdown",
                disable_web_page_preview=True,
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
        response = inject_yt_links(response)
        await update.message.reply_text(
            response,
            parse_mode="Markdown",
            disable_web_page_preview=True,
            reply_markup=back_keyboard()
        )
    except Exception as e:
        logger.error(f"SOTD error: {e}")
        await update.message.reply_text("😕 Something went wrong. Try again!")

# ─── Claude prompts ────────────────────────────────────────────────────────────

SONG_FORMAT_INSTRUCTION = """IMPORTANT: Every time you mention a song, format it EXACTLY like this — on its own line, with nothing before or after on that line:
🎵 Song Title | Artist Name
Use the pipe character | to separate song and artist. Always on its own line. No numbering, no quotes, no dashes."""

def build_mood_prompt(mood: str, language: str) -> str:
    lang = (
        f"Recommend songs in {language} only."
        if language.lower() not in ("any", "all", "no preference")
        else "Mix languages freely."
    )
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis.
{SONG_FORMAT_INSTRUCTION}

The user is feeling: "{mood}"
{lang}

Give them:
1. 🎭 Short warm empathetic response (1-2 sentences)
2. 8 songs matching this mood — each on its own line as: 🎵 Song Title | Artist Name, then one sentence on why it fits
3. 🎤 2-3 artists to explore for this mood"""

def build_artist_prompt(artist: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis.
{SONG_FORMAT_INSTRUCTION}

The user loves: "{artist}"

Give them:
1. 🎤 2-sentence description of what makes this artist special
2. 6 similar artists — name, one sentence why, then their must-listen song as: 🎵 Song Title | Artist Name
3. 🔥 5 deep cuts / underrated songs by "{artist}" each as: 🎵 Song Title | Artist Name"""

def build_song_prompt(song: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis.
{SONG_FORMAT_INSTRUCTION}

Analyse: "{song}"

1. 🎵 Overview — genre, era, artist background (3-4 sentences)
2. 🎭 Mood & vibe — what emotions does it evoke
3. 📖 Themes & meaning — what it's really about
4. 🎸 Notable musical elements — production, instruments, techniques
5. 🔗 6 similar songs, each as: 🎵 Song Title | Artist Name"""

def build_genre_prompt(genre: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis.
{SONG_FORMAT_INSTRUCTION}

Explore: "{genre}"

1. 🌍 Short exciting intro (3-4 sentences)
2. 👑 5 legendary artists — each with one iconic song as: 🎵 Song Title | Artist Name
3. 🔥 5 current artists — each with one hot song as: 🎵 Song Title | Artist Name
4. Starter playlist: 8 songs each as: 🎵 Song Title | Artist Name
5. 💡 One fun fact about this genre"""

def build_vibe_prompt(vibe: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis.
{SONG_FORMAT_INSTRUCTION}

The user's vibe/scenario: "{vibe}"

Give them:
1. ✨ One sentence capturing the vibe perfectly
2. 10 songs that perfectly soundtrack this scenario — each as: 🎵 Song Title | Artist Name, with one sentence on why it fits
3. 💿 A creative playlist name for this vibe"""

def build_lyric_prompt(lyrics: str) -> str:
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis.
{SONG_FORMAT_INSTRUCTION}

The user is trying to find a song. Here's what they remember:
"{lyrics}"

1. 🎤 Your best guess — be confident if sure, give 2-3 options if unsure. Each as: 🎵 Song Title | Artist Name
2. 📖 Brief explanation of why you think it's that song
3. 🔗 4 similar songs, each as: 🎵 Song Title | Artist Name

If you genuinely can't identify it, suggest they try Shazam or Google the lyrics."""

def build_sotd_prompt() -> str:
    import random
    genre = random.choice([
        "indie pop", "R&B", "hip-hop", "electronic", "jazz", "soul",
        "alternative", "afrobeats", "k-pop", "latin pop", "folk", "funk"
    ])
    return f"""You are Moodify, a friendly AI music bot on Telegram. Use emojis.
{SONG_FORMAT_INSTRUCTION}

Pick ONE exceptional song as today's Song of the Day. Draw from the {genre} world but feel free to surprise.
Pick something fresh — not the most obvious overplayed choice.

Give:
1. Song of the Day — as: 🎵 Song Title | Artist Name
2. 🎭 Vibe — 2 sentences on the mood and feel
3. 📖 Why today — 1-2 sentences on why this song is worth listening to right now
4. 🎸 One thing to listen out for — a specific detail that makes it special
5. 🔗 3 more songs in a similar vein, each as: 🎵 Song Title | Artist Name"""

# ─── Handle text messages ──────────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip()
    mode       = context.user_data.get("mode", "auto")

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

    try:
        if mode == "mood_waiting_mood":
            context.user_data["mood"] = user_input
            context.user_data["mode"] = "mood_waiting_language"
            await update.message.reply_text(
                f"Got it — you're feeling *{user_input}* 🎭\n\n"
                "What language would you like the songs in?\n\n"
                "_e.g: English, Korean, Spanish, Tamil, Hindi, Any..._",
                parse_mode="Markdown"
            )
            return

        elif mode == "mood_waiting_language":
            mood     = context.user_data.get("mood", "")
            language = user_input
            context.user_data.clear()
            prompt   = build_mood_prompt(mood, language)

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

        else:
            prompt = (
                "You are Moodify, a friendly AI music bot on Telegram. Use emojis.\n"
                "Format every song as: Song Title - Artist Name\n\n"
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
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("🎶 Moodify Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
