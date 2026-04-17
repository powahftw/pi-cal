from pathlib import Path

from plugins.plugin import Plugin
from plugins.plugin_result import PluginResult
from pi import Pi
from position import Position


class StaticTimestampPlugin(Plugin):
    name = "TIMESTAMP"

    def fetch(self):
        return PluginResult(lines=["2026-04-17 09:25"])


class FakeInky:
    WIDTH = 212
    HEIGHT = 104
    WHITE = 0
    BLACK = 1

    def set_image(self, screen):
        self.screen = screen

    def show(self):
        return None


def test_render_sample_timestamp_only(tmp_path):
    config = {
        "UPSCALE": 1,
        "SECONDS_BETWEEN_CHECKING_UPDATES": 1,
        "SECONDS_BETWEEN_POPUPS": 1,
        "PLUGIN_CACHE_DIR": str(tmp_path / ".plugin_cache"),
    }
    pi = Pi(FakeInky(), config)
    plugin = StaticTimestampPlugin(Position(0, 0, 212, 24), config)
    plugin._store_success_result(plugin.fetch())
    pi.plugins[plugin.name] = plugin

    pi.generate_new_screen()
    output_path = Path(tmp_path) / "timestamp-only.png"
    pi.screen.save(output_path)

    assert output_path.exists()
    histogram = pi.screen.histogram()
    assert histogram[0] > 0
    assert histogram[1] > 0
