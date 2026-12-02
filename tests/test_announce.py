import json
from pathlib import Path

import httpx
import pytest

from scripts.announce import (
    Deployment,
    Recipient,
    User,
    load_texts,
    main,
    pair_label,
    pick_text,
    plan,
    read_env,
    send_all,
    summary,
)


def _deployment(label: str, users: list[User], admins: set[int] = frozenset()) -> Deployment:
    return Deployment(label, f"token-{label}", frozenset(admins), tuple(users))


def test_plan_messages_each_person_once_from_the_first_bot_they_may_use() -> None:
    # 2 is blocked on PL but allowed on DE; 3 is blocked everywhere; 9 is an admin only on DE (not allowed there)
    pl = _deployment("PL", [User(1, "ru", True), User(2, "en", False), User(9, "ru", False)])
    de = _deployment(
        "DE", [User(1, "ru", True), User(2, "en", True), User(3, "ru", False), User(9, "ru", False)], admins={9}
    )

    recipients = plan([pl, de])

    assert [(r.telegram_id, r.deployment.label) for r in recipients] == [(1, "PL"), (2, "DE"), (9, "DE")]


def test_admins_count_as_allowed_and_admins_only_is_just_them() -> None:
    pl = _deployment("PL", [User(1, "ru", True), User(9, "ru", False)], admins={9})

    assert [r.telegram_id for r in plan([pl])] == [1, 9]
    assert [r.telegram_id for r in plan([pl], admins_only=True)] == [9]


def test_pick_text_by_locale_falls_back_to_the_other_one() -> None:
    assert pick_text({"ru": "привет", "en": "hi"}, "ru") == "привет"
    assert pick_text({"ru": "привет", "en": "hi"}, "en") == "hi"
    assert pick_text({"ru": "привет"}, "en") == "привет"
    assert pick_text({"en": "hi"}, "ru") == "hi"


def test_summary_counts_per_bot_and_language() -> None:
    pl = _deployment("PL", [User(1, "ru", True), User(2, "ru", True), User(3, "en", True)])

    assert summary(plan([pl])) == "  PL bot, en: 1\n  PL bot, ru: 2\n  total: 3 people"


def test_read_env_and_pair_label(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text('# comment\nBOT_TOKEN="abc"\nSOURCE_LANG=de\nTARGET_LANG=RU\nNATIVE_LANG=RU\n\nBROKEN\n')

    values = read_env(env)

    assert values["BOT_TOKEN"] == "abc"
    assert pair_label(values) == "DE"
    assert pair_label({"SOURCE_LANG": "PL", "TARGET_LANG": "RU"}) == "PL↔RU"


def test_load_texts_requires_one_and_checks_length(tmp_path: Path) -> None:
    ru = tmp_path / "ru.html"
    ru.write_text("  <b>Новое</b>\n")
    assert load_texts(ru, None) == {"ru": "<b>Новое</b>"}
    with pytest.raises(SystemExit):
        load_texts(None, None)
    ru.write_text("x" * 4097)
    with pytest.raises(SystemExit):
        load_texts(ru, None)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_send_all_sends_html_in_the_users_language_from_their_bot() -> None:
    seen: list[tuple[str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"ok": True})

    pl = _deployment("PL", [])
    recipients = [Recipient(1, "ru", pl), Recipient(2, "en", pl)]

    outcome = send_all(_client(handler), recipients, {"ru": "привет", "en": "hi"}, sleep=lambda _: None)

    assert outcome.sent == 2 and outcome.unreachable == 0 and outcome.failed == []
    assert seen[0][0] == "/bottoken-PL/sendMessage"
    assert seen[0][1]["chat_id"] == 1 and seen[0][1]["text"] == "привет" and seen[0][1]["parse_mode"] == "HTML"
    assert seen[1][1]["text"] == "hi"


def test_send_all_counts_blocked_users_retries_once_on_429_and_reports_other_errors() -> None:
    replies = {
        1: [httpx.Response(403, json={"ok": False, "description": "Forbidden: bot was blocked by the user"})],
        2: [
            httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 3}}),
            httpx.Response(200, json={"ok": True}),
        ],
        3: [httpx.Response(400, json={"ok": False, "description": "Bad Request: can't parse entities"})],
    }
    slept: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return replies[json.loads(request.content)["chat_id"]].pop(0)

    pl = _deployment("PL", [])
    recipients = [Recipient(n, "ru", pl) for n in (1, 2, 3)]

    outcome = send_all(_client(handler), recipients, {"ru": "x"}, sleep=slept.append)

    assert outcome.sent == 1 and outcome.unreachable == 1
    assert outcome.failed == ["PL: 400 Bad Request: can't parse entities"]
    assert 3.0 in slept


def test_send_all_never_reports_the_token_on_a_network_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed {request.url}")

    outcome = send_all(_client(handler), [Recipient(1, "ru", _deployment("PL", []))], {"ru": "x"}, sleep=lambda _: None)

    assert outcome.failed == ["PL: ConnectError"]


def test_main_dry_run_sends_nothing(tmp_path: Path, monkeypatch, capsys) -> None:
    ru = tmp_path / "ru.html"
    ru.write_text("<b>Новое</b>")
    monkeypatch.setattr("scripts.announce.load_deployment", lambda path: _deployment("PL", [User(1, "ru", True)]))
    monkeypatch.setattr("scripts.announce.send_all", lambda *a, **k: pytest.fail("sent in a dry run"))

    assert main(["--env", str(tmp_path / ".env"), "--ru", str(ru)]) == 0
    out = capsys.readouterr().out
    assert "PL bot, ru: 1" in out and "<b>Новое</b>" in out and "nothing sent" in out
