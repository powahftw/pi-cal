import json
import logging
import os
import re
import threading
import time

import requests


logger = logging.getLogger(__name__)
GITHUB_GIST_API = "https://api.github.com/gists/{}"
GIST_ID_PATTERN = re.compile(r"([0-9a-f]{20,})", re.IGNORECASE)


class RemoteConfigWatcher:
    def __init__(self, config, config_path, validate_config, request_restart):
        self.config = config
        self.config_path = config_path
        self.validate_config = validate_config
        self.request_restart = request_restart
        self.remote_source = (config.get("REMOTE_CONFIG_URL") or "").strip()
        self.interval = config.get("REMOTE_CONFIG_INTERVAL", 300)
        self.min_uptime = config.get("REMOTE_CONFIG_MIN_UPTIME", 30)
        self.gist_file = config.get("REMOTE_CONFIG_GIST_FILE", "config.json")
        self.github_token_env = config.get("REMOTE_CONFIG_GITHUB_TOKEN_ENV", "PI_CAL_GITHUB_TOKEN")
        self.timeout = config.get("REMOTE_CONFIG_TIMEOUT", 15)
        self._stop_event = threading.Event()
        self._thread = None
        self._started_at = time.monotonic()
        self._etag = None
        self._restart_pending = False
        self._session = requests.Session()

    @classmethod
    def validate_settings(cls, config):
        timeout = config.get("REMOTE_CONFIG_TIMEOUT", 15)
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("REMOTE_CONFIG_TIMEOUT must be a positive number")

    def enabled(self):
        return bool(self.remote_source)

    def start(self):
        if not self.enabled() or (self._thread and self._thread.is_alive()):
            return

        self._thread = threading.Thread(
            target=self._run_loop,
            name="remote-config-watcher",
            daemon=True,
        )
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1)
        self._session.close()

    def _run_loop(self):
        while not self._stop_event.is_set():
            try:
                self._check_once()
            except Exception as exc:
                logger.error("Remote config check failed: %s", exc, exc_info=True)
            self._stop_event.wait(timeout=self.interval)

    def _check_once(self):
        if not self.enabled():
            return

        if self._restart_pending and time.monotonic() - self._started_at >= self.min_uptime:
            logger.info("Applying previously downloaded remote config")
            self.request_restart()
            self._restart_pending = False
            return

        remote_text = self._fetch_remote_text()
        if remote_text is None:
            return

        remote_config = self.validate_config(json.loads(remote_text))
        local_config = self.validate_config(_load_json(self.config_path))

        if _canonical_json(remote_config) == _canonical_json(local_config):
            return

        logger.info("Remote config changed; writing %s", self.config_path)
        _write_atomic(self.config_path, _format_json(remote_config))

        if time.monotonic() - self._started_at >= self.min_uptime:
            self.request_restart()
        else:
            logger.info("Delaying restart until minimum uptime is reached")
            self._restart_pending = True

    def _fetch_remote_text(self):
        if _extract_gist_id(self.remote_source):
            return self._fetch_gist_text()
        return self._fetch_direct_text(self.remote_source)

    def _fetch_direct_text(self, url):
        headers = {}
        if self._etag:
            headers["If-None-Match"] = self._etag

        response = self._session.get(url, headers=headers, timeout=self.timeout)
        if response.status_code == 304:
            return None
        response.raise_for_status()
        self._etag = response.headers.get("ETag")
        return response.text

    def _fetch_gist_text(self):
        gist_id = _extract_gist_id(self.remote_source)
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._etag:
            headers["If-None-Match"] = self._etag

        token = os.getenv(self.github_token_env)
        if token:
            headers["Authorization"] = "Bearer {}".format(token)

        response = self._session.get(
            GITHUB_GIST_API.format(gist_id),
            headers=headers,
            timeout=self.timeout,
        )
        if response.status_code == 304:
            return None
        response.raise_for_status()
        self._etag = response.headers.get("ETag")

        gist = response.json()
        files = gist.get("files") or {}
        if self.gist_file in files:
            return files[self.gist_file]["content"]
        if len(files) == 1:
            return next(iter(files.values()))["content"]
        raise ValueError(
            "Gist {} does not contain {}".format(gist_id, self.gist_file)
        )


def _extract_gist_id(value):
    text = (value or "").strip()
    if GIST_ID_PATTERN.fullmatch(text):
        return text
    if "gist.github.com" not in text and "api.github.com/gists/" not in text:
        return None
    match = GIST_ID_PATTERN.search(text)
    return match.group(1) if match else None


def _load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _format_json(value):
    return json.dumps(value, indent=2, sort_keys=True) + "\n"


def _canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _write_atomic(path, content):
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    temp_path = path + ".tmp"
    with open(temp_path, "w", encoding="utf-8") as handle:
        handle.write(content)
    os.replace(temp_path, path)
