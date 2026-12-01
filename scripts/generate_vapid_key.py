"""
Make a VAPID key for Web Push (the installed app's notifications) and print it as an .env line:

    uv run python scripts/generate_vapid_key.py >> .env

One key per deployment, kept like any other secret (never in git). Changing it later invalidates every
browser subscription: the app re-subscribes the next time it is opened, until then reminders go to Telegram.
"""

from __future__ import annotations

from vocab_bot.webpush import generate_private_key

if __name__ == "__main__":
    print(f"VAPID_PRIVATE_KEY={generate_private_key()}")
