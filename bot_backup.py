import os
import anthropic
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters
)

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

claude = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

# ─── Claude helper ────────────────────────────────────────────────────────────

def ask_claude(prompt: str) -> str:
    message = claude.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text

# ─── /start ───────────────────────────────────────────────────────────────────

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [
            InlineKeyboardButton("🎭 Mood", callback_data="menu_mood"),
            InlineKeyboardButton("🎤 Artist", callback_data="menu_artist"),
        ],
        [
            InlineKeyboardButton("🎵 Song Analysis", callback_data="menu_song"),
            InlineKeyboardButton("🌍 Genre/Country", callback_data="menu_genre"),
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "🎶 *Welcome to Moodify Bot!*\n\n"
        "I'm your personal AI music assistant. Tell me how you're feeling, "
        "an artist you love, a song you want analysed, or a genre to explore "
        "— and I'll find the perfect music for you.\n\n"
        "Pick an option below or just type anything!",
        parse_mode="Markdown",
        reply_markup=reply_markup
    )

# ─── /help ────────────────────────────────────────────────────────────────────

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🎶 *Moodify Bot — Commands*\n\n"
        "*/mood* — Get songs based on your mood\n"
        "*/artist* — Discover music similar to an artist\n"
        "*/song* — Analyse a song's vibe and themes\n"
        "*/genre* — Explore a genre or country's music\n"
        "*/start* — Back to the main menu\n\n"
        "Or just type naturally — I understand plain English! 😊",
        parse_mode="Markdown"
    )

# ─── Menu button callbacks ────────────────────────────────────────────────────

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    prompts = {
        "menu_mood":   ("🎭 *Mood-based recommendations*\n\nHow are you feeling right now?\n\n_Examples: happy, sad, anxious, heartbroken, pumped up, can't sleep..._", "mood"),
        "menu_artist": ("🎤 *Artist-based recommendations*\n\nWhich artist do you love?\n\n_Examples: Drake, Taylor Swift, BTS, Bad Bunny..._", "artist"),
        "menu_song":   ("🎵 *Song analysis*\n\nWhat song do you want me to analyse?\n\n_Type the song name and artist, e.g. 'Blinding Lights by The Weeknd'_", "song"),
        "menu_genre":  ("🌍 *Genre/Country explorer*\n\nWhat genre or country's music do you want to explore?\n\n_Examples: K-pop, Afrobeats, Brazilian funk, Jazz, Indie folk..._", "genre"),
    }

    if query.data in prompts:
        text, mode = prompts[query.data]
        context.user_data["mode"] = mode
        await query.edit_message_text(text, parse_mode="Markdown")

# ─── Command shortcuts ────────────────────────────────────────────────────────

async def mood_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "mood"
    await update.message.reply_text(
        "🎭 How are you feeling right now?\n\n"
        "_Examples: happy, sad, anxious, heartbroken, pumped up..._",
        parse_mode="Markdown"
    )

async def artist_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "artist"
    await update.message.reply_text(
        "🎤 Which artist do you love?\n\n"
        "_Examples: Drake, Taylor Swift, BTS, Bad Bunny..._",
        parse_mode="Markdown"
    )

async def song_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "song"
    await update.message.reply_text(
        "🎵 Which song do you want me to analyse?\n\n"
        "_Type the song name and artist, e.g. 'Blinding Lights by The Weeknd'_",
        parse_mode="Markdown"
    )

async def genre_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["mode"] = "genre"
    await update.message.reply_text(
        "🌍 What genre or country's music do you want to explore?\n\n"
        "_Examples: K-pop, Afrobeats, Brazilian funk, Jazz..._",
        parse_mode="Markdown"
    )

# ─── Build Claude prompts ─────────────────────────────────────────────────────

def build_prompt(mode: str, user_input: str) -> str:
    base = "You are Moodify, a friendly and knowledgeable music recommendation bot. Format your response nicely for Telegram using emojis. Be specific with real song and artist names."

    if mode == "mood":
        return f"""{base}

The user says they are feeling: "{user_input}"

Give them:
1. 🎭 A short empathetic response to their mood (1-2 sentences)
2. 🎵 8 song recommendations that perfectly match this mood — for each song include:
   - Song name and artist
   - One sentence on why it fits their mood
3. 🎤 2-3 artists to explore for this mood

Keep it warm, personal and conversational."""

    elif mode == "artist":
        return f"""{base}

The user loves the artist: "{user_input}"

Give them:
1. 🎤 A quick 2-sentence description of what makes this artist special
2. 🎵 6 similar artists they'll love — for each include:
   - Artist name
   - One sentence on why they're similar
   - One must-listen song by them
3. 🔥 5 deep cut / underrated songs by "{user_input}" themselves that fans love

Keep it enthusiastic and music-nerd friendly."""

    elif mode == "song":
        return f"""{base}

The user wants to analyse this song: "{user_input}"

Give them:
1. 🎵 Song overview — genre, release era, artist background (3-4 sentences)
2. 🎭 Mood & vibe — what emotions does it evoke and why
3. 📖 Themes — what is the song really about (lyrics/meaning)
4. 🎸 Musical elements — notable production, instruments, or techniques
5. 🔗 6 similar songs they'll love if they like this one

Be insightful and interesting, like a music critic who actually loves music."""

    elif mode == "genre":
        return f"""{base}

The user wants to explore: "{user_input}"

Give them:
1. 🌍 A short exciting intro to this genre/scene (3-4 sentences)
2. 👑 5 essential/legendary artists in this genre — each with one iconic song
3. 🔥 5 current/trending artists in this genre right now — each with one hot song
4. 🎵 A starter playlist: 8 songs that are the perfect introduction to this genre
5. 💡 One fun fact about this genre or its origins

Make it feel like a passionate music fan is introducing them to something amazing."""

    else:
        # fallback: smart auto-detect
        return f"""{base}

The user sent this message: "{user_input}"

Figure out what they want (mood recommendation, artist recommendation, song analysis, or genre exploration) and respond helpfully with music recommendations. Use emojis and format nicely for Telegram."""

# ─── Handle all text messages ─────────────────────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_input = update.message.text.strip()
    mode = context.user_data.get("mode", "auto")

    # Show typing indicator
    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id,
        action="typing"
    )

    try:
        prompt = build_prompt(mode, user_input)
        response = ask_claude(prompt)

        # Reset mode after responding
        context.user_data["mode"] = "auto"

        # Add a "try another" keyboard
        keyboard = [[
            InlineKeyboardButton("🎭 Mood", callback_data="menu_mood"),
            InlineKeyboardButton("🎤 Artist", callback_data="menu_artist"),
        ], [
            InlineKeyboardButton("🎵 Analyse Song", callback_data="menu_song"),
            InlineKeyboardButton("🌍 Genre", callback_data="menu_genre"),
        ]]
        reply_markup = InlineKeyboardMarkup(keyboard)

        # Telegram has a 4096 char limit — split if needed
        if len(response) > 4000:
            chunks = [response[i:i+4000] for i in range(0, len(response), 4000)]
            for i, chunk in enumerate(chunks):
                if i == len(chunks) - 1:
                    await update.message.reply_text(chunk, reply_markup=reply_markup)
                else:
                    await update.message.reply_text(chunk)
        else:
            await update.message.reply_text(response, reply_markup=reply_markup)

    except Exception as e:
        await update.message.reply_text(
            "😕 Something went wrong. Please try again!\n\n"
            f"Error: {str(e)}"
        )

# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    app = Application.builder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("mood", mood_command))
    app.add_handler(CommandHandler("artist", artist_command))
    app.add_handler(CommandHandler("song", song_command))
    app.add_handler(CommandHandler("genre", genre_command))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("🎶 Moodify Bot is running...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
