"""Read config.toml from the project root and check it."""

from __future__ import annotations

import difflib
import tomllib
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = PROJECT_DIR / "config.toml"

# Built-in defaults; they also define which settings exist and what type each one has.
DEFAULTS: dict[str, dict] = {
    "search": {
        "max_results": 10,
        "types": "all",
        "engines": ["google cse", "yandex", "duckduckgo"],
        "image_engines": ["bing images", "google images", "brave.images", "wikicommons.images"],
        "max_keywords": 50,
        "workers": 4,
        "delay_seconds": 1.5,
        "timeout_seconds": 20,
    },
    "download": {
        "enabled": True,
        "folder": "downloads",
        "workers": 8,
        "per_website": 2,
        "max_file_mb": 25,
        "timeout_seconds": 25,
        "retries": 2,
    },
    "logs": {"folder": "logs"},
    "searxng": {
        "url": "http://localhost:8080/search",
        "auto_start": True,
        "auto_stop": True,
        "image": "searxng/searxng",
    },
}
_LISTS = ("types", "engines", "image_engines")  # a list, or one comma-separated string
_MAY_BE_ZERO = ("delay_seconds", "retries")


class ConfigError(ValueError):
    pass


def _check(name: str, value: object, default: object) -> object:
    key = name.split(".")[-1]
    if key in _LISTS:
        items = value.split(",") if isinstance(value, str) else value
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            raise ConfigError(f'{name} must be a list of names, like ["a", "b"].')
        items = [i.strip() for i in items if i.strip()]
        if not items:
            raise ConfigError(f"{name} is empty.")
        return items
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise ConfigError(f"{name} must be true or false, without quotes.")
        return value
    if isinstance(default, str):
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{name} must be text in quotes.")
        return value
    fraction_ok = key.endswith("_seconds") or key == "max_file_mb"
    if isinstance(value, bool) or not isinstance(value, (int, float) if fraction_ok else int):
        raise ConfigError(f"{name} must be a {'number' if fraction_ok else 'whole number'}, without quotes.")
    if not (value > 0 or (value == 0 and key in _MAY_BE_ZERO)):
        raise ConfigError(f"{name} must be more than 0.")
    return value


def _unknown(kind: str, name: str, known: list[str]) -> ConfigError:
    close = difflib.get_close_matches(name, known, 1)
    hint = f"Did you mean {close[0]!r}?" if close else f"Known: {', '.join(known)}"
    return ConfigError(f"Unknown {kind} {name!r}. {hint}")


def load_settings(path: Path = CONFIG_FILE) -> dict[str, dict]:
    """Defaults overlaid with the file, if there is one. Raises ConfigError on any mistake."""
    data: dict = {}
    if path.exists():
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
            raise ConfigError(f"{path} could not be read: {exc}") from exc
    try:
        for section, values in data.items():
            if section not in DEFAULTS:
                raise _unknown("section", section, list(DEFAULTS))
            if not isinstance(values, dict):
                raise ConfigError(f"{section} must be a [{section}] section.")
            for key in values:
                if key not in DEFAULTS[section]:
                    raise _unknown(f"setting in [{section}]", key, list(DEFAULTS[section]))
        return {
            section: {key: _check(f"{section}.{key}", data.get(section, {}).get(key, default), default)
                      for key, default in defaults.items()}
            for section, defaults in DEFAULTS.items()
        }
    except ConfigError as exc:
        raise ConfigError(f"Mistake in {path}:\n  {exc}") from None
