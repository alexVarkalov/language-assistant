from __future__ import annotations

import pytest

from tests.webapi.conftest import make_settings
from vocab_bot.config import Settings, _parse_user_ids
from vocab_bot.lang_detect import UnsupportedLanguagePairError
from vocab_bot.webpush import generate_private_key


def test_settings_from_env_happy_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("DUE_POLL_INTERVAL", "10")
    monkeypatch.setenv("SOURCE_LANG", "pl")
    monkeypatch.setenv("TARGET_LANG", "ru")
    monkeypatch.setenv("ADMIN_USER_IDS", "1, 2, bad")
    monkeypatch.setenv("SHORT_REVIEW_INTERVAL_MINUTES", "2")

    settings = Settings.from_env()

    assert settings.bot_token == "token"
    assert settings.deepl_api_key == "deepl-key"
    assert settings.due_poll_interval == 15
    assert settings.short_review_interval_minutes == 2
    assert settings.source_lang == "PL"
    assert settings.target_lang == "RU"
    assert settings.native_lang is None
    assert settings.admin_user_ids == frozenset({1, 2})
    assert settings.wordbank_path is None
    assert settings.webapp_url == "https://vocab.example.com"
    assert settings.webapp_api_host == "127.0.0.1"
    assert settings.webapp_api_port == 8080
    assert settings.webapp_initdata_max_age == 86400


def test_settings_from_env_reads_webapp_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("WEBAPP_URL", " https://vocab.example.com/ ")
    monkeypatch.setenv("WEBAPP_API_HOST", "0.0.0.0")
    monkeypatch.setenv("WEBAPP_API_PORT", "9000")
    monkeypatch.setenv("WEBAPP_INITDATA_MAX_AGE", "30")

    settings = Settings.from_env()

    assert settings.webapp_url == "https://vocab.example.com"
    assert settings.webapp_api_host == "0.0.0.0"
    assert settings.webapp_api_port == 9000
    assert settings.webapp_initdata_max_age == 60


def test_settings_from_env_rejects_http_webapp_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("WEBAPP_URL", "http://vocab.example.com")

    with pytest.raises(ValueError, match="WEBAPP_URL must be an https"):
        Settings.from_env()


def test_settings_from_env_invalid_webapp_port_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("WEBAPP_API_PORT", "not-a-port")

    assert Settings.from_env().webapp_api_port == 8080


def test_settings_from_env_reads_wordbank_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("WORDBANK_PATH", " data/ru_pl_dictionary.json ")

    settings = Settings.from_env()

    assert settings.wordbank_path == "data/ru_pl_dictionary.json"


def test_settings_from_env_rejects_same_script_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("SOURCE_LANG", "en")
    monkeypatch.setenv("TARGET_LANG", "pl")

    with pytest.raises(UnsupportedLanguagePairError):
        Settings.from_env()


def test_settings_missing_required_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BOT_TOKEN", raising=False)
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")

    with pytest.raises(ValueError, match="BOT_TOKEN is required"):
        Settings.from_env()


def test_settings_missing_deepl_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.delenv("DEEPL_API_KEY", raising=False)

    with pytest.raises(ValueError, match="DEEPL_API_KEY is required"):
        Settings.from_env()


def test_parse_user_ids_helper() -> None:
    assert _parse_user_ids("1;2,abc, 3") == frozenset({1, 2, 3})


def test_settings_from_env_requires_webapp_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.delenv("WEBAPP_URL", raising=False)

    with pytest.raises(ValueError, match="WEBAPP_URL is required"):
        Settings.from_env()


def test_settings_from_env_reads_native_lang(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("SOURCE_LANG", "pl")
    monkeypatch.setenv("TARGET_LANG", "ru")
    monkeypatch.setenv("NATIVE_LANG", " pl ")

    assert Settings.from_env().native_lang == "PL"


def test_settings_from_env_rejects_native_lang_outside_the_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    monkeypatch.setenv("SOURCE_LANG", "pl")
    monkeypatch.setenv("TARGET_LANG", "ru")
    monkeypatch.setenv("NATIVE_LANG", "en")

    with pytest.raises(ValueError, match="NATIVE_LANG"):
        Settings.from_env()


def _minimal_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DEEPL_API_KEY", "deepl-key")
    for name in (
        "SCHEDULER",
        "DESIRED_RETENTION",
        "MAX_INTERVAL_DAYS",
        "FSRS_PARAMETERS",
        "TTS_PROVIDER",
        "TTS_VOICES",
        "TTS_CACHE_DIR",
    ):
        monkeypatch.delenv(name, raising=False)


def test_scheduler_defaults_to_sm2(monkeypatch: pytest.MonkeyPatch) -> None:
    _minimal_env(monkeypatch)

    settings = Settings.from_env()

    assert (settings.scheduler, settings.desired_retention, settings.max_interval_days) == ("sm2", 0.9, 365)
    assert settings.fsrs_parameters is None


def test_scheduler_reads_fsrs_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    _minimal_env(monkeypatch)
    monkeypatch.setenv("SCHEDULER", " FSRS ")
    monkeypatch.setenv("DESIRED_RETENTION", "0.85")
    monkeypatch.setenv("MAX_INTERVAL_DAYS", "180")
    monkeypatch.setenv("FSRS_PARAMETERS", "0.2, 1.3,2.3")

    settings = Settings.from_env()

    assert (settings.scheduler, settings.desired_retention, settings.max_interval_days) == ("fsrs", 0.85, 180)
    assert settings.fsrs_parameters == (0.2, 1.3, 2.3)


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("SCHEDULER", "anki", "SCHEDULER"),
        ("DESIRED_RETENTION", "90", "DESIRED_RETENTION"),
        ("DESIRED_RETENTION", "high", "DESIRED_RETENTION"),
        ("FSRS_PARAMETERS", "0.2,x", "FSRS_PARAMETERS"),
    ],
)
def test_scheduler_settings_reject_typos(monkeypatch: pytest.MonkeyPatch, name: str, value: str, message: str) -> None:
    # A typo here would silently change how every card is scheduled, so it stops startup instead.
    _minimal_env(monkeypatch)
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match=message):
        Settings.from_env()


def test_tts_defaults_to_edge(monkeypatch: pytest.MonkeyPatch) -> None:
    _minimal_env(monkeypatch)

    settings = Settings.from_env()

    assert (settings.tts_provider, settings.tts_voices, settings.tts_cache_dir) == ("edge", (), "data/tts")


def test_tts_reads_provider_voices_and_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    _minimal_env(monkeypatch)
    monkeypatch.setenv("TTS_PROVIDER", "None")
    monkeypatch.setenv("TTS_VOICES", "de:de-DE-ChristophNeural, PL : pl-PL-MarekNeural")
    monkeypatch.setenv("TTS_CACHE_DIR", "/var/cache/tts")

    settings = Settings.from_env()

    assert settings.tts_provider == "none"
    assert settings.tts_voices == (("DE", "de-DE-ChristophNeural"), ("PL", "pl-PL-MarekNeural"))
    assert settings.tts_cache_dir == "/var/cache/tts"


@pytest.mark.parametrize(("name", "value"), [("TTS_PROVIDER", "piper"), ("TTS_VOICES", "de-DE-ChristophNeural")])
def test_tts_settings_reject_typos(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    _minimal_env(monkeypatch)
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError, match=name):
        Settings.from_env()


def test_push_is_off_without_a_vapid_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _minimal_env(monkeypatch)
    monkeypatch.delenv("VAPID_PRIVATE_KEY", raising=False)

    assert Settings.from_env().vapid_private_key is None


def test_reads_the_vapid_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _minimal_env(monkeypatch)
    key = generate_private_key()
    monkeypatch.setenv("VAPID_PRIVATE_KEY", f" {key} ")

    assert Settings.from_env().vapid_private_key == key


@pytest.mark.parametrize("value", ["not-a-key", "AAAA", "-----BEGIN PRIVATE KEY-----"])
def test_rejects_a_malformed_vapid_key(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    _minimal_env(monkeypatch)
    monkeypatch.setenv("VAPID_PRIVATE_KEY", value)

    with pytest.raises(ValueError, match="VAPID_PRIVATE_KEY"):
        Settings.from_env()


def test_app_name_is_optional(monkeypatch: pytest.MonkeyPatch) -> None:
    _minimal_env(monkeypatch)
    monkeypatch.delenv("APP_NAME", raising=False)
    assert Settings.from_env().app_name is None

    monkeypatch.setenv("APP_NAME", " Vocab ")
    assert Settings.from_env().app_name == "Vocab"


@pytest.mark.parametrize(
    ("source", "target", "native", "label"),
    [("RU", "DE", "RU", "DE"), ("PL", "RU", "RU", "PL"), ("PL", "RU", None, "PL↔RU")],
)
def test_pair_label_names_the_foreign_language(source: str, target: str, native: str | None, label: str) -> None:
    assert make_settings(source_lang=source, target_lang=target, native_lang=native).pair_label == label
