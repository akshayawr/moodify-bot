# 🎶 Moodify Bot

An AI-powered Telegram music recommendation bot using Claude AI.

## Features
- 🎭 Mood-based song recommendations
- 🎤 Artist-based recommendations & similar artists
- 🎵 Deep song analysis (vibe, themes, meaning)
- 🌍 Genre/country music explorer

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
```5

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
- `/help` — Help menu

## Notes
- Keep the terminal running while using the bot
- The bot works for ANYONE on Telegram — just share your bot username!
- No Spotify account needed
