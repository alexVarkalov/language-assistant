from __future__ import annotations

import base64
import binascii
import os
from dataclasses import dataclass

from vocab_bot.lang_detect import validate_language_pair


def load_dotenv_if_present() -> None:
    """Minimal .env loader to avoid an extra dependency; ignores parse errors."""
    path = os.path.join(os.getcwd(), ".env")
    if not os.path.isfile(path):
        return
    try:
        with open(path, encoding="utf-8") as handle:
            for raw_line in handle:
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except OSError:
        return


@dataclass(frozen=True)
class Settings:
    bot_token: str
    deepl_api_key: str | None
    deepl_plan: str
    translator: str
    source_lang: str
    target_lang: str
    database_url: str
    due_poll_interval: int
    short_review_interval_minutes: int
    admin_user_ids: frozenset[int]
    wordbank_path: str | None
    # One of source_lang/target_lang: the user's own language, driving review direction.
    # None (NATIVE_LANG unset) keeps the old behaviour of asking every card in a random direction.
    native_lang: str | None = None
    webapp_url: str | None = None
    webapp_api_host: str = "127.0.0.1"
    webapp_api_port: int = 8080
    webapp_initdata_max_age: int = 86400
    # Review scheduler (vocab_bot/scheduling.py): "sm2" (the original) or "fsrs".
    scheduler: str = "sm2"
    # FSRS only: the recall probability reviews are timed for, the longest gap, and fitted weights
    # (None = the library's defaults; fit them on the review_logs history once there is enough).
    desired_retention: float = 0.9
    max_interval_days: int = 365
    fsrs_parameters: tuple[float, ...] | None = None
    # Pronunciation in the Mini App (vocab_bot/speech.py): "edge" or "none"; per-language voice overrides
    # (("DE", "de-DE-ChristophNeural"), ...); where synthesised clips are cached.
    tts_provider: str = "edge"
    tts_voices: tuple[tuple[str, str], ...] = ()
    tts_cache_dir: str = "data/tts"
    # Web Push to the installed app (vocab_bot/webpush.py): the VAPID private key, base64url of the raw
    # 32-byte P-256 scalar (scripts/generate_vapid_key.py). None = no push; reminders go to Telegram only.
    vapid_private_key: str | None = None
    # APP_NAME: the installed app's name in the manifest instead of "Vocab DE" — for the site that serves
    # the one app for every language pair (docs/miniapp/deployment.md § "One app for all pairs").
    app_name: str | None = None
    # EXERCISES_PATH: a directory of grammar-test JSON files (vocab_bot/exercises.py), read by the API only.
    # None hides the app's Tests tab.
    exercises_path: str | None = None

    @property
    def pair_label(self) -> str:
        """The pair as the user calls it: the foreign language ("DE"), or both ("PL↔RU") without NATIVE_LANG."""
        pair = (self.source_lang, self.target_lang)
        foreign = [lang for lang in pair if lang != self.native_lang]
        return foreign[0] if len(foreign) == 1 else "↔".join(pair)

    @classmethod
    def from_env(cls) -> Settings:
        token = os.environ.get("BOT_TOKEN", "").strip()
        if not token:
            msg = "BOT_TOKEN is required"
            raise ValueError(msg)

        interval_raw = os.environ.get("DUE_POLL_INTERVAL", "45").strip()
        try:
            due_poll_interval = max(15, int(interval_raw))
        except ValueError:
            due_poll_interval = 45

        short_interval_raw = os.environ.get("SHORT_REVIEW_INTERVAL_MINUTES", "10").strip()
        try:
            short_review_interval_minutes = max(1, int(short_interval_raw))
        except ValueError:
            short_review_interval_minutes = 10

        deepl = os.environ.get("DEEPL_API_KEY", "").strip() or None
        # Default free: most keys from deepl.com/pro-api are Free-plan keys (api-free.deepl.com only).
        deepl_plan = os.environ.get("DEEPL_PLAN", "free").strip().lower()
        if deepl_plan not in {"auto", "free", "pro"}:
            deepl_plan = "free"

        translator = os.environ.get("TRANSLATOR", "deepl").strip().lower()
        if translator != "deepl":
            translator = "deepl"
        if not deepl:
            msg = "DEEPL_API_KEY is required (MyMemory is disabled)"
            raise ValueError(msg)

        source_lang = os.environ.get("SOURCE_LANG", "PL").strip().upper()
        target_lang = os.environ.get("TARGET_LANG", "RU").strip().upper()
        validate_language_pair(source_lang, target_lang)
        # The user's own language: the side a review asks them to recall while a card is new, and the
        # side shown as the prompt once they know it well. Which of SOURCE_LANG/TARGET_LANG is the
        # learner's differs per deployment, so there is no safe default — unset means random directions.
        native_lang = os.environ.get("NATIVE_LANG", "").strip().upper() or None
        if native_lang is not None and native_lang not in {source_lang, target_lang}:
            msg = f"NATIVE_LANG must be one of SOURCE_LANG/TARGET_LANG ({source_lang}/{target_lang}), got {native_lang}"
            raise ValueError(msg)
        admin_user_ids = _parse_user_ids(os.environ.get("ADMIN_USER_IDS", ""))
        database_url = os.environ.get(
            "DATABASE_URL",
            "postgresql+psycopg://postgres:postgres@localhost:5432/language_assistant",
        ).strip()
        if not database_url:
            msg = "DATABASE_URL is required"
            raise ValueError(msg)

        wordbank_path = os.environ.get("WORDBANK_PATH", "").strip() or None

        webapp_url = os.environ.get("WEBAPP_URL", "").strip().rstrip("/") or None
        if webapp_url is None:
            msg = "WEBAPP_URL is required (reviews and reminders live in the Mini App)"
            raise ValueError(msg)
        if not webapp_url.startswith("https://"):
            msg = "WEBAPP_URL must be an https:// URL (Telegram refuses plain http for Mini Apps)"
            raise ValueError(msg)
        webapp_api_host = os.environ.get("WEBAPP_API_HOST", "").strip() or "127.0.0.1"
        webapp_api_port = _int_env("WEBAPP_API_PORT", default=8080, minimum=1)
        webapp_initdata_max_age = _int_env("WEBAPP_INITDATA_MAX_AGE", default=86400, minimum=60)

        scheduler = os.environ.get("SCHEDULER", "").strip().lower() or "sm2"
        if scheduler not in SCHEDULERS:
            msg = f"SCHEDULER must be one of {', '.join(SCHEDULERS)}, got {scheduler!r}"
            raise ValueError(msg)
        desired_retention = _retention_env()
        max_interval_days = _int_env("MAX_INTERVAL_DAYS", default=365, minimum=1)
        fsrs_parameters = _parameters_env()

        tts_provider = os.environ.get("TTS_PROVIDER", "").strip().lower() or "edge"
        if tts_provider not in TTS_PROVIDERS:
            msg = f"TTS_PROVIDER must be one of {', '.join(TTS_PROVIDERS)}, got {tts_provider!r}"
            raise ValueError(msg)
        tts_voices = _voices_env()
        tts_cache_dir = os.environ.get("TTS_CACHE_DIR", "").strip() or "data/tts"
        vapid_private_key = _vapid_env()

        return cls(
            bot_token=token,
            deepl_api_key=deepl,
            deepl_plan=deepl_plan,
            translator=translator,
            source_lang=source_lang,
            target_lang=target_lang,
            database_url=database_url,
            due_poll_interval=due_poll_interval,
            short_review_interval_minutes=short_review_interval_minutes,
            admin_user_ids=admin_user_ids,
            wordbank_path=wordbank_path,
            native_lang=native_lang,
            webapp_url=webapp_url,
            webapp_api_host=webapp_api_host,
            webapp_api_port=webapp_api_port,
            webapp_initdata_max_age=webapp_initdata_max_age,
            scheduler=scheduler,
            desired_retention=desired_retention,
            max_interval_days=max_interval_days,
            fsrs_parameters=fsrs_parameters,
            tts_provider=tts_provider,
            tts_voices=tts_voices,
            tts_cache_dir=tts_cache_dir,
            vapid_private_key=vapid_private_key,
            app_name=os.environ.get("APP_NAME", "").strip()[:30] or None,
            exercises_path=os.environ.get("EXERCISES_PATH", "").strip() or None,
        )


SCHEDULERS = ("sm2", "fsrs")
TTS_PROVIDERS = ("edge", "none")
# Outside this range FSRS either barely schedules anything or floods the queue; a typo, most likely.
MIN_RETENTION, MAX_RETENTION = 0.7, 0.97


def _retention_env() -> float:
    raw = os.environ.get("DESIRED_RETENTION", "").strip()
    if not raw:
        return 0.9
    try:
        value = float(raw)
    except ValueError:
        value = -1.0
    if not MIN_RETENTION <= value <= MAX_RETENTION:
        msg = f"DESIRED_RETENTION must be a number from {MIN_RETENTION} to {MAX_RETENTION}, got {raw!r}"
        raise ValueError(msg)
    return value


def _parameters_env() -> tuple[float, ...] | None:
    """FSRS_PARAMETERS: the optimizer's comma-separated weights, or empty for the library defaults."""
    raw = os.environ.get("FSRS_PARAMETERS", "").strip()
    if not raw:
        return None
    try:
        return tuple(float(part) for part in raw.split(",") if part.strip())
    except ValueError as error:
        msg = f"FSRS_PARAMETERS must be comma-separated numbers: {error}"
        raise ValueError(msg) from error


def _voices_env() -> tuple[tuple[str, str], ...]:
    """TTS_VOICES: per-language overrides, "DE:de-DE-ChristophNeural, PL:pl-PL-MarekNeural"."""
    raw = os.environ.get("TTS_VOICES", "").strip()
    voices = []
    for part in raw.split(","):
        if not part.strip():
            continue
        lang, sep, voice = part.partition(":")
        if not sep or not lang.strip() or not voice.strip():
            msg = f"TTS_VOICES entries look like LANG:voice-name, got {part.strip()!r}"
            raise ValueError(msg)
        voices.append((lang.strip().upper(), voice.strip()))
    return tuple(voices)


def _vapid_env() -> str | None:
    raw = os.environ.get("VAPID_PRIVATE_KEY", "").strip()
    if not raw:
        return None
    try:
        decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except binascii.Error, ValueError:
        decoded = b""
    if len(decoded) != 32:
        msg = "VAPID_PRIVATE_KEY must be base64url of a raw 32-byte key (scripts/generate_vapid_key.py makes one)"
        raise ValueError(msg)
    return raw


def _int_env(name: str, *, default: int, minimum: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return max(minimum, int(raw))
    except ValueError:
        return default


def _parse_user_ids(raw: str) -> frozenset[int]:
    ids: set[int] = set()
    for part in raw.replace(";", ",").split(","):
        value = part.strip()
        if not value:
            continue
        try:
            ids.add(int(value))
        except ValueError:
            continue
    return frozenset(ids)
