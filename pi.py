from concurrent.futures import ThreadPoolExecutor
import logging
import time

import PIL
from PIL import Image

from display_palette import apply_display_palette, new_palette_image
from plugins.plugin import Plugin
from position import Position


logger = logging.getLogger(__name__)
FLIP_VERTICALLY = True

if hasattr(Image, "Resampling"):
    RESAMPLE_FILTER = Image.Resampling.LANCZOS
else:
    RESAMPLE_FILTER = Image.ANTIALIAS


class Pi:
    def __init__(self, inky, config):
        self.inky = inky
        self.config = config
        self.display_size = (
            inky.WIDTH * config["UPSCALE"],
            inky.HEIGHT * config["UPSCALE"],
        )
        self.screen = new_palette_image(self.display_size, inky.WHITE)
        self.plugins = {}
        self._executor = None

    def register_plugin(self, plugin_class, position):
        try:
            plugin = plugin_class(position, self.config)
            self.plugins[plugin.name] = plugin
            logger.info(
                "Plugin %s loaded - X: %s Y: %s Width: %s Height: %s",
                plugin.name,
                *position.get_border_box()
            )
            return True
        except Exception as exc:
            logger.exception("Error while registering plugin %s", plugin_class.name)
            return False

    def stop_plugins(self):
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)
            self._executor = None

    def maybe_update_and_refresh(self):
        logging.info("Checking plugin state...")
        executor = self._ensure_executor()
        need_refresh = False
        now = time.monotonic()
        for _, plugin in self._sorted_plugins():
            if plugin.tick(now, executor):
                need_refresh = True
        popups = self.collect_and_clear_popups()

        if need_refresh:
            self.generate_and_refresh_screen()

        for popup_text in popups:
            self.show_popup(popup_text)
            time.sleep(self.config["SECONDS_BETWEEN_POPUPS"])

        if popups:
            self.refresh_screen()

    def show_loading_screen(self):
        loading = Popup(["Loading..."], (self.inky.WIDTH, self.inky.HEIGHT), self.config)
        loading_screen = new_palette_image(self.display_size, self.inky.WHITE)
        self.add_image(loading.render_popup(), loading.position, background=loading_screen)
        self.refresh_image(loading_screen)

    def collect_and_clear_popups(self):
        pending_popups = []
        for _, plugin in self._sorted_plugins():
            pending_popups.extend(plugin.consume_popups())
        return pending_popups

    def generate_and_refresh_screen(self):
        self.generate_new_screen()
        self.refresh_screen()

    def generate_new_screen(self):
        logger.info("Generating screen")
        self.screen = new_palette_image(self.screen.size, self.inky.WHITE)
        for name, plugin in self._sorted_plugins():
            logger.info("Generating %s view...", name)
            result = plugin.get_current_result()
            self.add_image(plugin.render(result), plugin.position)

    def refresh_screen(self):
        self.refresh_image(self.screen)

    def refresh_image(self, image):
        logger.info("Refreshing screen")
        to_display = apply_display_palette(image.copy())
        if FLIP_VERTICALLY:
            to_display = to_display.transpose(PIL.Image.ROTATE_180)
        to_display.thumbnail((self.inky.WIDTH, self.inky.HEIGHT), RESAMPLE_FILTER)
        self.inky.set_image(to_display)
        self.inky.show()

    def show_popup(self, popup_text):
        logger.info("Processing popup: %s", popup_text)
        popup = Popup([popup_text], (self.inky.WIDTH, self.inky.HEIGHT), self.config)
        popup_screen = self.screen.copy()
        self.add_image(popup.render_popup(), popup.position, background=popup_screen)
        self.refresh_image(popup_screen)

    def add_image(self, img, position, background=None):
        background = background if background is not None else self.screen
        logger.info("Adding image (%s) in position %s", img.size, position.get_bounding_box())
        if position.border:
            PIL.ImageDraw.Draw(background).rectangle(
                position.get_bounding_box(),
                fill=self.inky.WHITE,
            )
        background.paste(img, position.get_content_box()[:2])
        return background

    def _sorted_plugins(self):
        return sorted(self.plugins.items(), key=lambda item: item[1].position.get_z_index())

    def _ensure_executor(self):
        if self._executor is None:
            self._executor = ThreadPoolExecutor(max_workers=max(1, len(self.plugins)))
        return self._executor


class Popup(Plugin):
    name = "POPUP"
    width, height = 120, 35
    border_size = 2

    def __init__(self, text, parent_size, config):
        middle_x, middle_y = tuple(value // 2 for value in parent_size)
        start_x = middle_x - (Popup.width // 2)
        start_y = middle_y - (Popup.height // 2)
        centered_pos = Position(
            start_x,
            start_y,
            Popup.width,
            Popup.height,
            self.border_size,
            config["UPSCALE"],
        )
        super(Popup, self).__init__(centered_pos, config)
        self.text = text

    def render_popup(self):
        return self.render_lines(self.text)
