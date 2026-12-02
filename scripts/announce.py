"""
Send a one-off announcement (what's new) to every user of the bots, once per person.

Run on the host, from any checkout, naming every deployment's `.env` in order of preference: a person who
uses several bots gets the message once, from the first bot listed that they may use (allowed or admin).
Each user gets the text in their bot language (the Russian or the English file; with only one given,
everyone gets that one). Texts are Telegram HTML (`<b>`, `<i>`, `<a href>`, `<code>`), max 4096 characters.

Dry run (default): prints how many people each bot would message, per language, and the texts. Nothing is
sent:

    uv run python -m scripts.announce --env ~/language-assistant/.env \\
        --env ~/language-assistant-ru-en/.env --env ~/language-assistant-ru-de/.env \\
        --ru /tmp/news.ru.html --en /tmp/news.en.html

Preview in your own chat first, then send to everyone:

    ... --admins-only --send
    ... --send

Never sent without the owner's explicit go-ahead for that text (see CLAUDE.md § "Announcements").
"""

from __future__ import annotations

import argparse
import sys
import time
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

from vocab_bot.i18n import resolve_locale

MAX_LENGTH = 4096
SEND_INTERVAL_SECONDS = 0.05  # Telegram allows ~30 messages/second per bot; stay well below


@dataclass(frozen=True)
class User:
    telegram_id: int
    locale: str
    is_allowed: bool


@dataclass(frozen=True)
class Deployment:
    label: str  # "PL", for the report
    token: str
    admins: frozenset[int]
    users: tuple[User, ...]


@dataclass(frozen=True)
class Recipient:
    telegram_id: int
    locale: str
    deployment: Deployment


@dataclass
class Outcome:
    sent: int = 0
    unreachable: int = 0  # blocked the bot, deleted the account: nothing to do
    failed: list[str] = field(default_factory=list)


def read_env(path: Path) -> dict[str, str]:
    """A deployment's `.env` as a dict (the same format `load_dotenv_if_present` reads)."""
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def parse_ids(raw: str) -> frozenset[int]:
    return frozenset(int(part) for part in raw.replace(" ", "").split(",") if part.lstrip("-").isdigit())


def pair_label(env: dict[str, str]) -> str:
    pair = [env.get("SOURCE_LANG", "PL").upper(), env.get("TARGET_LANG", "RU").upper()]
    native = env.get("NATIVE_LANG", "").upper()
    foreign = [lang for lang in pair if lang != native]
    return foreign[0] if len(foreign) == 1 else "↔".join(pair)


def load_deployment(path: Path) -> Deployment:
    env = read_env(path)
    engine = create_engine(env["DATABASE_URL"])
    try:
        with engine.connect() as conn:
            rows = conn.execute(text("SELECT telegram_id, preferred_locale, language_code, is_allowed FROM users"))
            users = tuple(
                User(int(telegram_id), resolve_locale(preferred, language), bool(allowed))
                for telegram_id, preferred, language, allowed in rows
            )
    finally:
        engine.dispose()
    return Deployment(pair_label(env), env["BOT_TOKEN"], parse_ids(env.get("ADMIN_USER_IDS", "")), users)


def plan(deployments: Iterable[Deployment], *, admins_only: bool = False) -> list[Recipient]:
    """Who gets the message and from which bot: everyone with access, once, from the first bot listed."""
    recipients: list[Recipient] = []
    seen: set[int] = set()
    for deployment in deployments:
        for user in deployment.users:
            is_admin = user.telegram_id in deployment.admins
            if user.telegram_id in seen or not (is_admin if admins_only else is_admin or user.is_allowed):
                continue
            seen.add(user.telegram_id)
            recipients.append(Recipient(user.telegram_id, user.locale, deployment))
    return recipients


def pick_text(texts: dict[str, str], locale: str) -> str:
    return texts.get(locale) or texts.get("en") or texts["ru"]


def summary(recipients: list[Recipient]) -> str:
    per_bot = Counter((recipient.deployment.label, recipient.locale) for recipient in recipients)
    lines = [f"  {label} bot, {locale}: {count}" for (label, locale), count in sorted(per_bot.items())]
    return "\n".join([*lines, f"  total: {len(recipients)} people"])


def send_all(
    client: httpx.Client,
    recipients: list[Recipient],
    texts: dict[str, str],
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> Outcome:
    outcome = Outcome()
    for recipient in recipients:
        payload = {
            "chat_id": recipient.telegram_id,
            "text": pick_text(texts, recipient.locale),
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        url = f"https://api.telegram.org/bot{recipient.deployment.token}/sendMessage"
        for attempt in range(2):
            try:
                response = client.post(url, json=payload, timeout=15)
            except httpx.HTTPError as exc:
                # The URL holds the bot token: report the error type only, never the exception text.
                outcome.failed.append(f"{recipient.deployment.label}: {type(exc).__name__}")
                break
            if response.status_code == 429 and attempt == 0:
                sleep(float(response.json().get("parameters", {}).get("retry_after", 5)))
                continue
            if response.is_success:
                outcome.sent += 1
            elif response.status_code in (400, 403) and _is_gone(response):
                outcome.unreachable += 1
            else:
                description = response.json().get("description", "") if _is_json(response) else ""
                outcome.failed.append(f"{recipient.deployment.label}: {response.status_code} {description}")
            break
        sleep(SEND_INTERVAL_SECONDS)
    return outcome


def _is_json(response: httpx.Response) -> bool:
    return response.headers.get("content-type", "").startswith("application/json")


def _is_gone(response: httpx.Response) -> bool:
    description = response.json().get("description", "").lower() if _is_json(response) else ""
    return any(sign in description for sign in ("blocked", "chat not found", "deactivated", "kicked"))


def load_texts(ru: Path | None, en: Path | None) -> dict[str, str]:
    texts = {locale: path.read_text(encoding="utf-8").strip() for locale, path in (("ru", ru), ("en", en)) if path}
    if not texts:
        raise SystemExit("give --ru and/or --en")
    for locale, body in texts.items():
        if not body or len(body) > MAX_LENGTH:
            raise SystemExit(f"the {locale} text must be 1-{MAX_LENGTH} characters, it is {len(body)}")
    return texts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env", type=Path, action="append", required=True, help="a deployment's .env; repeat")
    parser.add_argument("--ru", type=Path, help="the Russian text (Telegram HTML)")
    parser.add_argument("--en", type=Path, help="the English text (Telegram HTML)")
    parser.add_argument("--admins-only", action="store_true", help="only ADMIN_USER_IDS: a preview")
    parser.add_argument("--send", action="store_true", help="actually send (default: dry run)")
    args = parser.parse_args(argv)

    texts = load_texts(args.ru, args.en)
    recipients = plan([load_deployment(path) for path in args.env], admins_only=args.admins_only)
    print(("Sending to" if args.send else "Would send to") + ":\n" + summary(recipients))
    if not args.send:
        for locale, body in texts.items():
            print(f"\n--- {locale} ---\n{body}")
        print("\nDry run: nothing sent. Add --send to send.")
        return 0

    with httpx.Client() as client:
        outcome = send_all(client, recipients, texts)
    print(f"Sent: {outcome.sent}. Unreachable (blocked the bot or gone): {outcome.unreachable}.")
    for failure in outcome.failed:
        print(f"Failed: {failure}")
    return 1 if outcome.failed else 0


if __name__ == "__main__":
    sys.exit(main())
