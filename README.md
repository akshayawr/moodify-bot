# 🎶 Moodify Bot

An AI-powered Telegram music recommendation bot using Claude AI.

## Features
- 🎭 Mood-based song recommendations
- 🎤 Artist-based recommendations & similar artists
- 🎵 Deep song analysis (vibe, themes, meaning)
- 🌍 Genre/country music explorer
- 💚 Swipe app: swipe on song previews and Claude learns your taste (`public/swipe`, `api/swipe.py`)

## Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Add your API keys
Open the `.env` file and replace the placeholders:
```
TELEGRAM_TOKEN=your_telegram_bot_token_here
ANTHROPIC_API_KEY=your_claude_api_key_here
```

### 3. Run the bot
```bash
source venv/bin/activate
python3 bot.py
```

### 4. Open Telegram
Search for your bot by its username and start chatting!

## Commands
- `/start` — Main menu
- `/mood` — Mood-based recommendations
- `/artist` — Artist-based recommendations  
- `/song` — Song analysis
- `/genre` — Genre/country explorer
- `/swipe` — Open the swipe app
- `/guess` — Guess the song from a 3 second clip
- `/battle` — Pick a champion from 8 songs
- `/help` — Help menu

## Deployment (Vercel)
Telegram sends each message to `api/webhook.py`. `TELEGRAM_TOKEN` and
`ANTHROPIC_API_KEY` are set as Vercel environment variables.

```bash
vercel deploy --prod
python3 set_webhook.py https://<your-project>.vercel.app
```

Re-run `set_webhook.py` after changing the Telegram token, or after running
`bot.py` locally (local polling turns the webhook off).

## Notes
- The bot works for ANYONE on Telegram — just share your bot username!
- No Spotify account needed
