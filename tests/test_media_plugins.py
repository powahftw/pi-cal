from pathlib import Path

from PIL import Image

from plugins.media import GifPlugin, ImagePlugin, PixelArtPlugin
from plugins.plugin_result import PluginResult
from position import Position


def make_config(tmp_path):
    return {
        "UPSCALE": 1,
        "SECONDS_BETWEEN_CHECKING_UPDATES": 1,
        "SECONDS_BETWEEN_POPUPS": 1,
        "PLUGIN_CACHE_DIR": str(tmp_path),
    }


def test_image_plugin_renders_static_frame(tmp_path):
    image_path = Path(tmp_path) / "sample.png"
    Image.new("L", (16, 16), color=0).save(image_path)

    class SampleImage(ImagePlugin):
        name = "IMG"

    SampleImage.image_path = str(image_path)

    plugin = SampleImage(Position(0, 0, 40, 24), make_config(tmp_path))
    result = plugin.fetch()
    image = plugin.render(result)

    assert image.size == (40, 24)


def test_gif_plugin_advances_frames(tmp_path):
    gif_path = Path(tmp_path) / "sample.gif"
    frame_a = Image.new("L", (8, 8), color=0)
    frame_b = Image.new("L", (8, 8), color=255)
    frame_a.save(
        gif_path,
        save_all=True,
        append_images=[frame_b],
        duration=[100, 100],
        loop=0,
    )

    class SampleGif(GifPlugin):
        name = "GIF"

    SampleGif.image_path = str(gif_path)

    plugin = SampleGif(Position(0, 0, 40, 24), make_config(tmp_path))
    assert plugin._frame_index == 0
    assert plugin.advance_animation(PluginResult(lines=[])) is True
    assert plugin._frame_index == 1


def test_pixel_art_plugin_renders_frame(tmp_path):
    class SamplePixelArt(PixelArtPlugin):
        name = "PIX"
        frames = (
            (
                (0, 1, 0),
                (1, 1, 1),
                (0, 1, 0),
            ),
        )
        pixel_scale = 3

    plugin = SamplePixelArt(Position(0, 0, 30, 30), make_config(tmp_path))
    image = plugin.render(plugin.fetch())
    assert image.size == (30, 30)
