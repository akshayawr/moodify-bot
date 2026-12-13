"""Point Telegram at the deployed bot: python3 set_webhook.py https://your-project.vercel.app"""
import asyncio
import sys

from telegram import Bot, MenuButtonWebApp, Update, WebAppInfo

from api.webhook import webhook_secret
from bot import TELEGRAM_TOKEN


async def main(base_url: str):
    async with Bot(TELEGRAM_TOKEN) as bot:
        await bot.set_webhook(
            f"{base_url.rstrip('/')}/api/webhook",
            secret_token=webhook_secret(),
            allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY],
        )
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp("Swipe", WebAppInfo(f"{base_url.rstrip('/')}/swipe/"))
        )
        info = await bot.get_webhook_info()
        print(f"@{bot.username} -> {info.url} (last error: {info.last_error_message})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1]))
