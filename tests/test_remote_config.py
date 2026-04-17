import json
from pathlib import Path

from remote_config import RemoteConfigWatcher, _extract_gist_id


class FakeResponse:
    def __init__(self, payload, status_code=200, headers=None):
        self.payload = payload
        self.status_code = status_code
        self.headers = headers or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload

    @property
    def text(self):
        return json.dumps(self.payload)


def test_remote_config_writes_file_and_requests_restart(tmp_path):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"UPSCALE": 1}\n', encoding="utf-8")

    updated = {"UPSCALE": 2}
    requested = []

    watcher = RemoteConfigWatcher(
        config={
            "REMOTE_CONFIG_URL": "https://example.com/config.json",
            "REMOTE_CONFIG_INTERVAL": 60,
            "REMOTE_CONFIG_MIN_UPTIME": 0,
            "REMOTE_CONFIG_GIST_FILE": "config.json",
            "REMOTE_CONFIG_GITHUB_TOKEN_ENV": "PI_CAL_GITHUB_TOKEN",
            "REMOTE_CONFIG_TIMEOUT": 5,
        },
        config_path=str(config_path),
        validate_config=lambda data: data,
        request_restart=lambda: requested.append(True),
    )
    watcher._session.get = lambda *args, **kwargs: FakeResponse(updated)

    watcher._check_once()

    assert json.loads(config_path.read_text(encoding="utf-8")) == updated
    assert requested == [True]


def test_extract_gist_id_supports_full_urls():
    assert _extract_gist_id("https://gist.github.com/user/0123456789abcdef0123") == "0123456789abcdef0123"
