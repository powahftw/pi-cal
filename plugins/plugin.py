import json
import logging
import os
import re
import threading
import time

import PIL
from PIL import ImageDraw, ImageFont

from display_palette import new_palette_image
from .plugin_result import PluginResult, PluginStatus

try:
    from font_fredoka_one import FredokaOne
except ImportError:
    FredokaOne = None


logger = logging.getLogger(__name__)


class FitMode:
    NOTHING = 1
    ELIPSIZE = 2
    ADJUST_FONT = 3


class Plugin:
    name = "UNNAMED"
    fetch_timeout = 30
    fetch_interval = None
    animation_interval = None
    required_config_keys = ()

    TEXT_COLOR, TEXT_BACKGROUND_COLOR = 1, 0

    def __init__(self, position, config):
        self.position = position
        self.config = config
        self.base_font_size = 12 * self.config["UPSCALE"]
        self._font_cache = {}

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker_thread = None
        self._active_fetch_thread = None
        self._pending_popups = []
        self._dirty = True
        self._backoff_seconds = 0
        self._next_animation_time = None
        self._result = self._load_persisted_result() or PluginResult(
            lines=["Loading..."],
            status=PluginStatus.LOADING,
        )

    @classmethod
    def validate_config(cls, config):
        return None

    def fetch(self):
        return PluginResult(lines=["(not implemented)"])

    def render(self, result):
        if result.status == PluginStatus.ERROR:
            image = self.render_error(result)
        elif result.status == PluginStatus.LOADING:
            image = self.render_loading(result)
        else:
            image = self.render_content(result)
        self._draw_status_indicator(image, result.status)
        return image

    def start(self):
        if self._worker_thread and self._worker_thread.is_alive():
            return

        self._worker_thread = threading.Thread(
            target=self._fetch_loop,
            name="plugin-{}".format(self.name.lower().replace(" ", "-")),
            daemon=True,
        )
        self._worker_thread.start()

    def stop(self):
        self._stop_event.set()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=1)

    def get_current_result(self):
        with self._lock:
            return self._result.clone()

    def consume_popups(self):
        with self._lock:
            pending_popups = list(self._pending_popups)
            self._pending_popups = []
            return pending_popups

    def consume_dirty(self):
        with self._lock:
            self._advance_animation_if_due_locked()
            is_dirty = self._dirty
            self._dirty = False
            return is_dirty

    def render_loading(self, result):
        return self.render_lines(list(result.lines or ["Loading..."]))

    def render_error(self, result):
        lines = [self.name, self._shorten(result.error_message or "unknown error")]
        return self.render_lines(lines)

    def render_content(self, result):
        lines = list(result.lines)
        if result.status == PluginStatus.STALE:
            if lines:
                lines[0] = "! {}".format(lines[0])
            else:
                lines = ["! stale"]
        return self.render_lines(lines)

    def should_animate(self, result):
        return result.is_displayable() and self.next_animation_interval(result) is not None

    def next_animation_interval(self, result):
        return self.animation_interval

    def advance_animation(self, result):
        return False

    def render_lines(self, lines, fit_mode=FitMode.NOTHING, font_size=None):
        offset_left, curr_height = 3, 3
        _, _, max_width, max_height = self.position.get_content_box()
        text_image = new_palette_image(
            (max_width, max_height),
            Plugin.TEXT_BACKGROUND_COLOR,
        )
        text_on = PIL.ImageDraw.Draw(text_image)
        font_size = font_size or self.base_font_size
        font = self._get_font(font_size)

        for raw_line in lines:
            line = str(raw_line)
            fitted_line, fitted_font = self.fit_text(
                line,
                max_width - offset_left,
                fit_mode,
                font_size,
            )
            _, line_height = self._measure_text(fitted_font, fitted_line)
            if curr_height + line_height > max_height:
                break

            text_on.text(
                (offset_left, curr_height),
                fitted_line,
                font=fitted_font,
                fill=Plugin.TEXT_COLOR,
            )
            curr_height += line_height

        return text_image

    def _fetch_loop(self):
        while not self._stop_event.is_set():
            status = self._fetch_once()
            if status == PluginStatus.ERROR:
                self._backoff_seconds = min(self._backoff_seconds * 2 + 30, 600)
            else:
                self._backoff_seconds = 0

            wait_seconds = self.fetch_interval_seconds() + self._backoff_seconds
            self._stop_event.wait(timeout=wait_seconds)

    def _fetch_once(self):
        with self._lock:
            active_fetch = self._active_fetch_thread

        if active_fetch and active_fetch.is_alive():
            logger.warning("[%s] previous fetch still running; keeping stale data", self.name)
            self._mark_stale_locked()
            return self.get_current_result().status

        result_box = []
        error_box = []

        def run_fetch():
            try:
                result_box.append(self._normalize_result(self.fetch()))
            except Exception as exc:
                error_box.append(exc)

        worker = threading.Thread(target=run_fetch, daemon=True)
        with self._lock:
            self._active_fetch_thread = worker
        worker.start()
        worker.join(timeout=self.fetch_timeout)

        if worker.is_alive():
            logger.warning("[%s] fetch() timed out after %ss", self.name, self.fetch_timeout)
            self._mark_stale_locked()
            return self.get_current_result().status

        with self._lock:
            self._active_fetch_thread = None

        if error_box:
            error = error_box[0]
            logger.error(
                "[%s] fetch() raised: %s",
                self.name,
                error,
                exc_info=(type(error), error, error.__traceback__),
            )
            self._store_error_result(error_box[0])
        else:
            self._store_success_result(result_box[0])

        return self.get_current_result().status

    def _mark_stale_locked(self):
        with self._lock:
            current = self._result
            if current.lines and current.lines != ["Loading..."]:
                stale_result = PluginResult(
                    lines=list(current.lines),
                    status=PluginStatus.STALE,
                    payload=dict(current.payload),
                )
            else:
                stale_result = PluginResult(
                    lines=list(current.lines or ["Loading..."]),
                    status=PluginStatus.LOADING,
                    payload=dict(current.payload),
                )
            self._update_result_locked(stale_result)

    def _store_error_result(self, error):
        with self._lock:
            lines = list(self._result.lines)
            if not lines and self._result.status == PluginStatus.LOADING:
                lines = ["Loading..."]
            error_result = PluginResult(
                lines=lines,
                status=PluginStatus.ERROR,
                error_message=str(error),
                payload=dict(self._result.payload),
            )
            self._update_result_locked(error_result)

    def _store_success_result(self, result):
        popups = list(result.popups)
        stored_result = result.without_popups()

        with self._lock:
            if popups:
                self._pending_popups.extend(popups)
            self._update_result_locked(stored_result)

        if stored_result.status == PluginStatus.OK:
            self._persist_result(stored_result)

    def _update_result_locked(self, new_result):
        if self._result_signature(new_result) != self._result_signature(self._result):
            self._dirty = True
        self._result = new_result

    def _normalize_result(self, result):
        if not isinstance(result, PluginResult):
            raise TypeError(
                "{}.fetch() must return PluginResult, got {}".format(
                    self.__class__.__name__,
                    type(result).__name__,
                )
            )

        return PluginResult(
            lines=[str(line) for line in result.lines],
            popups=[str(popup) for popup in result.popups],
            status=result.status,
            error_message=result.error_message,
            payload=dict(result.payload or {}),
        )

    def fetch_interval_seconds(self):
        return self.fetch_interval or self.config["SECONDS_BETWEEN_CHECKING_UPDATES"]

    def fit_text(self, line, max_width, fit_mode, font_size):
        minimum_font_size = max(6, self.config["UPSCALE"] * 2)
        current_font_size = int(font_size)
        fitted_line = line
        font = self._get_font(current_font_size)
        line_width, _ = self._measure_text(font, fitted_line)

        if fit_mode == FitMode.NOTHING or line_width < max_width:
            return fitted_line, font

        while line_width >= max_width and fitted_line and current_font_size >= minimum_font_size:
            if fit_mode == FitMode.ELIPSIZE:
                fitted_line = fitted_line[:-1]
                line_width, _ = self._measure_text(font, fitted_line + "..")
            elif fit_mode == FitMode.ADJUST_FONT:
                current_font_size -= 1
                font = self._get_font(current_font_size)
                line_width, _ = self._measure_text(font, fitted_line)

        if fit_mode == FitMode.ELIPSIZE:
            fitted_line += ".."

        return fitted_line, font

    def _draw_status_indicator(self, image, status):
        if image.width < 6 or image.height < 6:
            return

        size = max(4, min(8, min(image.size) // 5))
        margin = 2
        left = max(1, image.width - size - margin)
        top = margin
        right = image.width - margin
        bottom = top + size
        draw = ImageDraw.Draw(image)

        if status == PluginStatus.OK:
            draw.ellipse((left, top, right, bottom), fill=self.TEXT_COLOR)
        elif status == PluginStatus.LOADING:
            draw.ellipse((left, top, right, bottom), outline=self.TEXT_COLOR)
        elif status == PluginStatus.STALE:
            draw.rectangle(
                (left, top, right, bottom),
                outline=self.TEXT_COLOR,
                fill=self.TEXT_BACKGROUND_COLOR,
            )
            draw.line((left, bottom, right, top), fill=self.TEXT_COLOR)
        elif status == PluginStatus.ERROR:
            draw.line((left, top, right, bottom), fill=self.TEXT_COLOR)
            draw.line((left, bottom, right, top), fill=self.TEXT_COLOR)

    def _persist_result(self, result):
        cache_path = self._cache_path()
        try:
            os.makedirs(os.path.dirname(cache_path), exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as cache_file:
                json.dump(
                    {
                        "lines": result.lines,
                        "payload": result.payload,
                    },
                    cache_file,
                )
        except (OSError, TypeError) as exc:
            logger.warning("[%s] failed to persist cached result: %s", self.name, exc)

    def _load_persisted_result(self):
        cache_path = self._cache_path()
        if not os.path.exists(cache_path):
            return None

        try:
            with open(cache_path, "r", encoding="utf-8") as cache_file:
                persisted = json.load(cache_file)
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("[%s] failed to load cached result: %s", self.name, exc)
            return None

        lines = persisted.get("lines")
        if not isinstance(lines, list):
            return None

        payload = persisted.get("payload") or {}
        if not isinstance(payload, dict):
            payload = {}

        return PluginResult(
            lines=[str(line) for line in lines],
            status=PluginStatus.STALE,
            payload=payload,
        )

    def _cache_path(self):
        safe_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", self.name.lower()).strip("_")
        filename = "{}.json".format(safe_name or "plugin")
        return os.path.join(self.config["PLUGIN_CACHE_DIR"], filename)

    def _result_signature(self, result):
        return (
            tuple(result.lines),
            result.status,
            result.error_message,
            self._payload_signature(result.payload),
        )

    def _shorten(self, value, limit=24):
        if len(value) <= limit:
            return value
        return value[: limit - 2] + ".."

    def _get_font(self, font_size):
        size = max(1, int(font_size))
        if size not in self._font_cache:
            self._font_cache[size] = self._load_font(size)
        return self._font_cache[size]

    def _load_font(self, font_size):
        if FredokaOne:
            try:
                return ImageFont.truetype(FredokaOne, font_size)
            except OSError:
                logger.warning("Failed to load FredokaOne font, falling back to default font")
        return ImageFont.load_default()

    def _measure_text(self, font, text):
        if hasattr(font, "getbbox"):
            left, top, right, bottom = font.getbbox(text)
            return right - left, bottom - top
        return font.getsize(text)

    def _payload_signature(self, payload):
        return json.dumps(payload, sort_keys=True, default=str)

    def _advance_animation_if_due_locked(self):
        interval = self.next_animation_interval(self._result)
        if not interval or interval <= 0:
            self._next_animation_time = None
            return

        now = time.monotonic()
        if self._next_animation_time is None:
            self._next_animation_time = now + interval
            return

        if not self.should_animate(self._result):
            self._next_animation_time = now + interval
            return

        advanced = False
        while self._next_animation_time is not None and now >= self._next_animation_time:
            advanced = self.advance_animation(self._result) or advanced
            next_interval = self.next_animation_interval(self._result)
            if not next_interval or next_interval <= 0:
                self._next_animation_time = None
            else:
                self._next_animation_time += next_interval

        if advanced:
            self._dirty = True
