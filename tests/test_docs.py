"""The docs keep up with the code: every setting, bot command and API endpoint is documented.

These checks are mechanical on purpose: they catch the forgotten paragraph, not a wrong one. What the
docs say about behaviour is kept current by the "Docs are part of the change" rule in CLAUDE.md.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
ENV_EXAMPLE = (ROOT / ".env.example").read_text(encoding="utf-8")
API_DOC = (ROOT / "docs/miniapp/api.md").read_text(encoding="utf-8")


def _settings_read_by_config() -> set[str]:
    source = (ROOT / "vocab_bot/config.py").read_text(encoding="utf-8")
    return set(re.findall(r'(?:environ\.get|environ\[|getenv|_env\w*)\(?\s*"([A-Z][A-Z0-9_]+)"', source))


def _env_example_keys() -> set[str]:
    # "KEY=value" and the commented-out "# KEY=value" of optional settings
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", ENV_EXAMPLE, flags=re.MULTILINE))


def _bot_commands() -> set[str]:
    source = (ROOT / "vocab_bot/handlers/__init__.py").read_text(encoding="utf-8")
    return set(re.findall(r'CommandHandler\(\s*"(\w+)"', source))


def _api_routes() -> set[tuple[str, str]]:
    routes = set()
    for path in (ROOT / "vocab_bot/webapi/routes").glob("*.py"):
        for method, route in re.findall(
            r'@router\.(get|post|put|delete|patch)\(\s*"([^"]+)"', path.read_text(encoding="utf-8")
        ):
            routes.add((method.upper(), "/api" + route))  # every router is mounted under /api (webapi/app.py)
    return routes


def _params_blank(path: str) -> str:
    return re.sub(r"\{[^}]*\}", "{}", path)


def test_the_scanners_find_something() -> None:
    # A refactor that moves these (another file, another call style) must not make the checks below vacuous.
    assert {"BOT_TOKEN", "WEBAPP_URL", "VAPID_PRIVATE_KEY"} <= _settings_read_by_config()
    assert {"start", "login", "wordbank"} <= _bot_commands()
    assert ("POST", "/api/auth/login") in _api_routes()


def test_every_setting_is_in_env_example() -> None:
    missing = _settings_read_by_config() - _env_example_keys()
    assert not missing, f"add to .env.example: {sorted(missing)}"


def test_every_env_example_setting_is_in_readme() -> None:
    missing = {key for key in _env_example_keys() if f"`{key}" not in README}
    assert not missing, f"describe in README.md § Configuration: {sorted(missing)}"


def test_every_bot_command_is_in_readme() -> None:
    missing = {name for name in _bot_commands() if not re.search(rf"`/{name}\b", README)}
    assert not missing, f"describe in README.md § Bot usage: {sorted(missing)}"


def test_every_api_endpoint_is_in_api_doc() -> None:
    documented = _params_blank(API_DOC)
    missing = {
        f"{method} {route}"
        for method, route in _api_routes()
        if not re.search(rf"`{method} {re.escape(_params_blank(route))}[`?\s]", documented)
    }
    assert not missing, f"document in docs/miniapp/api.md: {sorted(missing)}"
