"""Errors the scraper raises on purpose, with messages meant for the user."""


class ConfigError(ValueError):
    """config.toml has a mistake."""


class BlockedQueryError(ValueError):
    """The guard refused a keyword."""


class SearxngUnavailableError(RuntimeError):
    """SearXNG is not running and could not be started."""
