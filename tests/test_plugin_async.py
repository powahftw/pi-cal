import threading
import types
import sys

import pytest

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


def make_config(tmp_path):
    config = dict(TEST_CONFIG)
    config["PLUGIN_CACHE_DIR"] = str(tmp_path)
    return config


def test_successful_fetch_updates_result_and_popups(tmp_path):
    plugin = StatefulPlugin(make_position(), make_config(tmp_path))

    plugin._fetch_once()

    result = plugin.get_current_result()
    assert result.status == PluginStatus.OK
    assert result.lines == ["fresh data"]
    assert plugin.consume_popups() == ["Heads up"]
    assert plugin.consume_dirty() is True
    assert plugin.consume_dirty() is False


def test_timeout_marks_existing_data_as_stale(tmp_path):
    plugin = StatefulPlugin(make_position(), make_config(tmp_path))
    plugin._fetch_once()
    plugin.consume_dirty()

    plugin.mode = "timeout"
    plugin._fetch_once()

    result = plugin.get_current_result()
    assert result.status == PluginStatus.STALE
    assert result.lines == ["fresh data"]

    plugin.block_event.set()


def test_first_timeout_keeps_loading_state(tmp_path):
    plugin = StatefulPlugin(make_position(), make_config(tmp_path))
    plugin.mode = "timeout"

    plugin._fetch_once()

    result = plugin.get_current_result()
    assert result.status == PluginStatus.LOADING
    assert result.lines == ["Loading..."]

    plugin.block_event.set()


def test_fetch_error_surfaces_error_status(tmp_path):
    plugin = StatefulPlugin(make_position(), make_config(tmp_path))
    plugin._fetch_once()
    plugin.consume_dirty()

    plugin.mode = "error"
    plugin._fetch_once()

    result = plugin.get_current_result()
    assert result.status == PluginStatus.ERROR
    assert result.error_message == "boom"
    assert plugin.consume_dirty() is True


def test_timeout_after_error_reuses_last_good_data_as_stale(tmp_path):
    plugin = StatefulPlugin(make_position(), make_config(tmp_path))
    plugin._fetch_once()
    plugin.consume_dirty()

    plugin.mode = "error"
    plugin._fetch_once()
    plugin.consume_dirty()

    plugin.mode = "timeout"
    plugin._fetch_once()

    result = plugin.get_current_result()
    assert result.status == PluginStatus.STALE
    assert result.lines == ["fresh data"]

    plugin.block_event.set()


def test_successful_results_are_loaded_from_cache_as_stale(tmp_path):
    config = make_config(tmp_path)
    plugin = StatefulPlugin(make_position(), config)
    plugin._fetch_once()

    restored_plugin = StatefulPlugin(make_position(), config)

    restored_result = restored_plugin.get_current_result()
    assert restored_result.status == PluginStatus.STALE
    assert restored_result.lines == ["fresh data"]


def test_validate_config_only_requires_enabled_plugin_keys():
    class NeedsFoo:
        required_config_keys = ("FOO",)

    validate_config(dict(TEST_CONFIG))

    with pytest.raises(ValueError, match="FOO"):
        validate_config(dict(TEST_CONFIG), [NeedsFoo])
