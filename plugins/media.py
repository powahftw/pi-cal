import PIL
from PIL import Image, ImageSequence

from display_palette import apply_display_palette, new_palette_image
from .plugin import Plugin
from .plugin_result import PluginResult


class ImagePlugin(Plugin):
    fetch_interval = 24 * 60 * 60

    def __init__(self, position, config):
        super(ImagePlugin, self).__init__(position, config)
        with Image.open(self.get_image_path()) as image:
            self._image = self._prepare_frame(image)

    def fetch(self):
        return PluginResult(lines=[self.name], payload={"media_type": "image"})

    def get_image_path(self):
        if not getattr(self, "image_path", None):
            raise ValueError("{} must define image_path".format(self.__class__.__name__))
        return self.image_path

    def render_content(self, result):
        return self._image.copy()

    def _prepare_frame(self, image):
        image = image.convert("L")
        _, _, max_width, max_height = self.position.get_content_box()
        frame = image.copy()
        frame.thumbnail((max_width, max_height), Image.Resampling.NEAREST)

        canvas = new_palette_image((max_width, max_height), self.TEXT_BACKGROUND_COLOR)
        left = (max_width - frame.width) // 2
        top = (max_height - frame.height) // 2
        canvas.paste(apply_display_palette(frame.convert("P")), (left, top))
        return canvas


class GifPlugin(ImagePlugin):
    animation_interval = 1.0

    def __init__(self, position, config):
        Plugin.__init__(self, position, config)
        self._frames, self._durations = self._load_frames()
        self._frame_index = 0

    def fetch(self):
        return PluginResult(
            lines=[self.name],
            payload={
                "media_type": "gif",
                "frame_count": len(self._frames),
            },
        )

    def render_content(self, result):
        return self._frames[self._frame_index].copy()

    def next_animation_interval(self, result):
        if len(self._frames) <= 1:
            return None
        return self._durations[self._frame_index]

    def advance_animation(self, result):
        if len(self._frames) <= 1:
            return False
        self._frame_index = (self._frame_index + 1) % len(self._frames)
        return True

    def _load_frames(self):
        frames = []
        durations = []
        with Image.open(self.get_image_path()) as image:
            for frame in ImageSequence.Iterator(image):
                frames.append(self._prepare_frame(frame))
                durations.append(max(frame.info.get("duration", 100) / 1000.0, 0.1))

        if not frames:
            raise ValueError("{} has no frames".format(self.get_image_path()))

        return frames, durations


class PixelArtPlugin(Plugin):
    frames = ()
    animation_interval = None
    pixel_scale = 1

    def __init__(self, position, config):
        super(PixelArtPlugin, self).__init__(position, config)
        self._frame_index = 0
        self._frames = [self._render_pixels(frame) for frame in self.get_frames()]

    def fetch(self):
        return PluginResult(
            lines=[self.name],
            payload={
                "media_type": "pixel_art",
                "frame_count": len(self._frames),
            },
        )

    def get_frames(self):
        if not self.frames:
            raise ValueError("{} must define at least one pixel frame".format(self.__class__.__name__))
        return self.frames

    def render_content(self, result):
        return self._frames[self._frame_index].copy()

    def advance_animation(self, result):
        if len(self._frames) <= 1:
            return False
        self._frame_index = (self._frame_index + 1) % len(self._frames)
        return True

    def _render_pixels(self, pixels):
        _, _, max_width, max_height = self.position.get_content_box()
        pixel_size = max(1, int(self.pixel_scale * self.config["UPSCALE"]))
        art_height = len(pixels) * pixel_size
        art_width = max(len(row) for row in pixels) * pixel_size
        canvas = new_palette_image((max_width, max_height), self.TEXT_BACKGROUND_COLOR)
        draw = PIL.ImageDraw.Draw(canvas)
        left = max((max_width - art_width) // 2, 0)
        top = max((max_height - art_height) // 2, 0)

        for row_index, row in enumerate(pixels):
            for column_index, value in enumerate(row):
                if not value:
                    continue
                x0 = left + column_index * pixel_size
                y0 = top + row_index * pixel_size
                draw.rectangle(
                    (x0, y0, x0 + pixel_size - 1, y0 + pixel_size - 1),
                    fill=self.TEXT_COLOR,
                )

        return canvas
