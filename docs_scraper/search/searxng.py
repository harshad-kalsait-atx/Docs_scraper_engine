"""Check on SearXNG, and run its Docker container just for the time it is needed."""

from __future__ import annotations

import re
import subprocess
import time
from typing import Callable
from urllib.parse import urlsplit, urlunsplit

import requests

from ..core.config import (
    PROJECT_DIR,
    SEARXNG_AUTO_START,
    SEARXNG_AUTO_STOP,
    SEARXNG_IMAGE,
    SEARXNG_URL,
    USER_AGENT,
)
from ..core.errors import SearxngUnavailableError
from ..core.runlog import logger


class SearxngServer:
    """The SearXNG at the configured address.

    As a context manager it makes sure SearXNG runs inside the block, and stops it
    afterwards if it is our container.
    """

    CONTAINER = "docs-scraper-searxng"  # our own name, so a container the user started is never touched
    START_TIMEOUT_SEC = 90

    def __init__(self, say: Callable[[str], None] = logger.info):
        self.say = say
        self._ours = False

    def engines(self, timeout: float = 10) -> dict[str, list[str]]:
        """Engines SearXNG has loaded, with their categories. Raises if SearXNG can't be used."""
        parts = urlsplit(SEARXNG_URL)
        url = urlunsplit(parts._replace(path=re.sub(r"/search/?$", "/config", parts.path)))
        try:
            resp = requests.get(url, timeout=timeout, headers={"User-Agent": USER_AGENT})
            resp.raise_for_status()
            return {e["name"]: e["categories"] for e in resp.json()["engines"]}
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            raise SearxngUnavailableError(
                f"SearXNG is not answering at {SEARXNG_URL}. Start it with:\n"
                '  docker run --rm -d --name searxng -p 8080:8080 -v "${PWD}\\searxng:/etc/searxng" '
                "searxng/searxng"
            ) from exc

    def __enter__(self) -> SearxngServer:
        if not SEARXNG_AUTO_START:
            self.engines()  # raises with instructions if it isn't running
            return self
        if self._is_up():
            try:
                self._ours = self._container_is_running()  # left over from a run that was killed
            except SearxngUnavailableError:  # SearXNG without Docker
                self._ours = False
            self.say("SearXNG is already running." if self._ours else
                     "SearXNG was already running before this command, so it will be left running.")
            return self
        try:
            self._start()
        except BaseException:  # including Ctrl+C while waiting
            try:
                self._docker("rm", "-f", self.CONTAINER)
            except SearxngUnavailableError:
                pass
            raise
        self._ours = True
        return self

    def __exit__(self, *exc_info: object) -> None:
        if self._ours and SEARXNG_AUTO_STOP:
            self._stop()

    def _is_up(self) -> bool:
        try:
            self.engines(timeout=3)
            return True
        except SearxngUnavailableError:
            return False

    @staticmethod
    def _docker(*args: str, timeout: float = 60) -> subprocess.CompletedProcess:
        logger.debug("DOCKER | docker %s", " ".join(args))
        try:
            result = subprocess.run(["docker", *args], capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=timeout)
        except FileNotFoundError:
            raise SearxngUnavailableError("SearXNG needs Docker, but the 'docker' command was not "
                                          "found. Install Docker Desktop.") from None
        except subprocess.TimeoutExpired:
            raise SearxngUnavailableError(f"Docker did not finish 'docker {args[0]}' in time.") from None
        if result.returncode:
            logger.debug("DOCKER | exit code %d | %s", result.returncode, result.stderr.strip())
        return result

    def _container_is_running(self) -> bool:
        return self._docker("inspect", "-f", "{{.State.Running}}", self.CONTAINER).stdout.strip() == "true"

    def _start(self) -> None:
        parts = urlsplit(SEARXNG_URL)
        if parts.hostname not in ("localhost", "127.0.0.1"):
            raise SearxngUnavailableError(f"SearXNG is not answering at {SEARXNG_URL}, and only a "
                                          "SearXNG on this computer can be started automatically.")
        if self._docker("info", "-f", "{{.ServerVersion}}").returncode:
            raise SearxngUnavailableError("Docker is not running. Start Docker Desktop, wait until it "
                                          "is ready, and run the command again.")
        self.say("Starting SearXNG in Docker (the very first time it is downloaded, which takes a while)...")
        started = time.monotonic()
        if not self._container_is_running():
            self._docker("rm", "-f", self.CONTAINER)  # a dead leftover would block the name
            run = self._docker("run", "--rm", "-d", "--name", self.CONTAINER,
                               "-p", f"127.0.0.1:{parts.port or 80}:8080",
                               "-v", f"{PROJECT_DIR / 'searxng'}:/etc/searxng", SEARXNG_IMAGE, timeout=900)
            if run.returncode:
                raise SearxngUnavailableError(f"Docker could not start SearXNG: {run.stderr.strip()}")
        while not self._is_up():
            if time.monotonic() - started > self.START_TIMEOUT_SEC or not self._container_is_running():
                logs = self._docker("logs", "--tail", "30", self.CONTAINER)
                logger.error("SearXNG did not start. Its last output:\n%s%s", logs.stdout, logs.stderr)
                raise SearxngUnavailableError("SearXNG was started but never became ready; "
                                              "the log file has its output.")
            time.sleep(0.5)
        self.say(f"SearXNG is ready ({time.monotonic() - started:.0f}s).")

    def _stop(self) -> None:
        if self._docker("stop", "-t", "3", self.CONTAINER).returncode:
            logger.warning("Could not stop SearXNG. Stop it with: docker stop %s", self.CONTAINER)
        else:
            self.say("SearXNG stopped.")
