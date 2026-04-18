import sys
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor

from app_config import validate_config
from position import Position


if "PIL" not in sys.modules:
    pil_module = types.ModuleType("PIL")
    pil_module.Image = types.SimpleNamespace(new=lambda *args, **kwargs: None)
    pil_module.ImageDraw = types.SimpleNamespace(Draw=lambda *args, **kwargs: None)
    pil_module.ImageFont = types.SimpleNamespace(
        load_default=lambda: object(),
        truetype=lambda *args, **kwargs: object(),
    )
    sys.modules["PIL"] = pil_module
    sys.modules["PIL.ImageDraw"] = pil_module.ImageDraw
    sys.modules["PIL.ImageFont"] = pil_module.ImageFont

if "font_fredoka_one" not in sys.modules:
    font_module = types.ModuleType("font_fredoka_one")
    font_module.FredokaOne = "FredokaOne"
    sys.modules["font_fredoka_one"] = font_module

from plugins.plugin import Plugin
from plugins.plugin_result import PluginResult, PluginStatus


TEST_CONFIG = {
    "UPSCALE": 1,
    "SECONDS_BETWEEN_CHECKING_UPDATES": 1,
    "SECONDS_BETWEEN_POPUPS": 1,
}


class StatefulPlugin(Plugin):
    name = "TEST PLUGIN"
    fetch_timeout = 0.05

    def __init__(self, position, config):
        super(StatefulPlugin, self).__init__(position, config)
        self.mode = "success"
        self.block_event = threading.Event()

    def fetch(self):
        if self.mode == "success":
            return PluginResult(lines=["fresh data"], popups=["Heads up"])
        if self.mode == "timeout":
            self.block_event.wait(1)
            return PluginResult(lines=["late data"])
        if self.mode == "error":
            raise RuntimeError("boom")
        return PluginResult(lines=["fallback"])


def make_position():
    return Position(0, 0, 50, 20)


def wait_for_completion(plugin, executor, timeout=0.2):
    deadline = time.monotonic() + timeout
    dirty = False
    while time.monotonic() < deadline:
        dirty = plugin.tick(time.monotonic(), executor) or dirty
        if plugin._fetch_future is None:
            break
        time.sleep(0.01)
    return dirty


def test_successful_fetch_updates_result_and_popups():
    plugin = StatefulPlugin(make_position(), dict(TEST_CONFIG))

    with ThreadPoolExecutor(max_workers=1) as executor:
        plugin.tick(time.monotonic(), executor)
        dirty = wait_for_completion(plugin, executor)

    result = plugin.get_current_result()
    assert dirty is True
    assert result.status == PluginStatus.OK
    assert result.lines == ["fresh data"]
    assert plugin.consume_popups() == ["Heads up"]


def test_timeout_keeps_last_good_lines_without_visual_stale_state():
    plugin = StatefulPlugin(make_position(), dict(TEST_CONFIG))

    with ThreadPoolExecutor(max_workers=1) as executor:
        plugin.tick(time.monotonic(), executor)
        wait_for_completion(plugin, executor)

        plugin.mode = "timeout"
        plugin.tick(time.monotonic() + plugin.fetch_interval_seconds(), executor)
        time.sleep(plugin.fetch_timeout + 0.02)
        dirty = plugin.tick(time.monotonic(), executor)

    result = plugin.get_current_result()
    assert dirty is False
    assert result.status == PluginStatus.OK
    assert result.lines == ["fresh data"]
    plugin.block_event.set()


def test_first_timeout_keeps_loading_state():
    plugin = StatefulPlugin(make_position(), dict(TEST_CONFIG))
    plugin.mode = "timeout"

    with ThreadPoolExecutor(max_workers=1) as executor:
        plugin.tick(time.monotonic(), executor)
        time.sleep(plugin.fetch_timeout + 0.02)
        dirty = plugin.tick(time.monotonic(), executor)

    result = plugin.get_current_result()
    assert dirty is False
    assert result.status == PluginStatus.LOADING
    assert result.lines == ["Loading..."]
    plugin.block_event.set()


def test_fetch_error_surfaces_error_status():
    plugin = StatefulPlugin(make_position(), dict(TEST_CONFIG))

    with ThreadPoolExecutor(max_workers=1) as executor:
        plugin.tick(time.monotonic(), executor)
        wait_for_completion(plugin, executor)

        plugin.mode = "error"
        plugin.tick(time.monotonic() + plugin.fetch_interval_seconds(), executor)
        dirty = wait_for_completion(plugin, executor)

    result = plugin.get_current_result()
    assert dirty is True
    assert result.status == PluginStatus.ERROR
    assert result.error_message == "boom"


def test_validate_config_only_checks_core_settings():
    validate_config(dict(TEST_CONFIG))
