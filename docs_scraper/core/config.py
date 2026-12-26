"""Settings: reads and checks config.toml, and offers the values as constants."""

from __future__ import annotations

import difflib
import json
import os
import re
import tomllib
from pathlib import Path

from .errors import ConfigError
from .file_types import parse_types

PROJECT_DIR = Path(__file__).resolve().parents[2]
CONFIG_FILE = PROJECT_DIR / "config.toml"

# Built-in defaults; they also define which settings exist and what type each one has.
DEFAULTS: dict[str, dict] = {
    "search": {
        "max_results": 10,
        "per_engine": False,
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


def save_settings(changes: dict[str, dict], path: Path = CONFIG_FILE) -> None:
    """Change values in the file, e.g. {"search": {"max_results": 5}}, keeping its comments."""
    text = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    for section, values in changes.items():
        for key, value in values.items():
            value = _check(f"{section}.{key}", value, DEFAULTS[section][key])
            text = _set_line(text, section, key, json.dumps(value, ensure_ascii=False))
    try:
        saved = tomllib.loads(text)
        ok = all(saved[s][k] == v for s, values in changes.items() for k, v in values.items())
    except (tomllib.TOMLDecodeError, KeyError):
        ok = False
    if not ok:  # e.g. a list spread over several lines
        raise ConfigError(f"{path} is laid out in a way that can't be updated automatically. Edit it by hand.")
    temp = path.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    os.replace(temp, path)


def _set_line(text: str, section: str, key: str, value: str) -> str:
    header = re.search(rf"^\[{section}\][^\n]*$", text, re.MULTILINE)
    if not header:
        return f"{text.rstrip()}\n\n[{section}]\n{key} = {value}\n".lstrip()
    following = re.search(r"^\[", text[header.end():], re.MULTILINE)
    end = header.end() + following.start() if following else len(text)
    body = text[header.end():end]
    # The value, then an optional comment, which stays.
    line = re.compile(rf"""^{key}[ \t]*=[ \t]*(?:"[^"\n]*"|\[[^\]\n]*\]|[^#\n]*?)([ \t]*(?:\#[^\n]*)?)$""", re.MULTILINE)
    if line.search(body):
        body = line.sub(lambda m: f"{key} = {value}{m[1]}", body, count=1)
    else:
        body = f"\n{key} = {value}{body}"
    return text[:header.end()] + body + text[end:]


_cfg = load_settings()
_search, _download = _cfg["search"], _cfg["download"]

SEARXNG_URL = os.environ.get("SEARXNG_URL") or _cfg["searxng"]["url"]
SEARXNG_AUTO_START = _cfg["searxng"]["auto_start"]
SEARXNG_AUTO_STOP = _cfg["searxng"]["auto_stop"]
SEARXNG_IMAGE = _cfg["searxng"]["image"]

DEFAULT_ENGINES = ",".join(_search["engines"])
IMAGE_ENGINES = ",".join(_search["image_engines"])
DEFAULT_MAX_RESULTS = _search["max_results"]
PER_ENGINE = _search["per_engine"]
MAX_BATCH_QUERIES = _search["max_keywords"]
SEARCH_WORKERS = _search["workers"]
SEARCH_DELAY_SEC = _search["delay_seconds"]
SEARCH_TIMEOUT_SEC = _search["timeout_seconds"]
ENGINE_REST_SEC = 190  # leave a blocked engine alone this long (SearXNG suspends it for 180)

DOWNLOAD_BY_DEFAULT = _download["enabled"]
DEFAULT_DOWNLOAD_DIR = _download["folder"]
DOWNLOAD_WORKERS = _download["workers"]
DOWNLOADS_PER_HOST = _download["per_website"]
MAX_DOWNLOAD_BYTES = int(_download["max_file_mb"] * 1024 * 1024)
DOWNLOAD_TIMEOUT_SEC = _download["timeout_seconds"]
DOWNLOAD_RETRIES = _download["retries"]
DOWNLOAD_DEADLINE_SEC = 120  # for one whole file

DEFAULT_LOG_DIR = _cfg["logs"]["folder"]
USER_AGENT = "Mozilla/5.0 (compatible; CollegeDocsScraper/1.0; educational project)"

try:
    DEFAULT_TYPES = parse_types(",".join(_search["types"]))
except ValueError as _exc:
    raise ConfigError(f"Mistake in {CONFIG_FILE}:\n  search.types: {_exc}") from None
