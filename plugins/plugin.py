import json
import logging
import time

import PIL
from PIL import ImageFont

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

    TEXT_COLOR, TEXT_BACKGROUND_COLOR = 1, 0

    def __init__(self, position, config):
        self.position = position
        self.config = config
        self.base_font_size = 12 * self.config["UPSCALE"]
        self._font_cache = {}
        self._result = PluginResult(lines=["Loading..."], status=PluginStatus.LOADING)
        self._pending_popups = []
        self._fetch_future = None
        self._timed_out_future = None
        self._fetch_started_at = None
        self._next_fetch_at = 0.0
        self._backoff_seconds = 0
        self._next_animation_time = None

    def fetch(self):
        return PluginResult(lines=["(not implemented)"])

    def render(self, result):
        if result.status == PluginStatus.ERROR:
            return self.render_error(result)
        if result.status == PluginStatus.LOADING:
            return self.render_loading(result)
        return self.render_content(result)

    def tick(self, now, executor):
        dirty = self._poll_fetch(now)
        dirty = self._advance_animation_if_due(now) or dirty
        self._cleanup_timed_out_fetch()
        if self._should_start_fetch(now):
            self._start_fetch(now, executor)
        return dirty

    def get_current_result(self):
        return self._result.clone()

    def consume_popups(self):
        pending_popups = list(self._pending_popups)
        self._pending_popups = []
        return pending_popups

    def render_loading(self, result):
        return self.render_lines(list(result.lines or ["Loading..."]))

    def render_error(self, result):
        lines = ["! {}".format(self.name), self._shorten(result.error_message or "unknown error")]
        return self.render_lines(lines)

    def render_content(self, result):
        return self.render_lines(list(result.lines))

    def should_animate(self, result):
        return result.status == PluginStatus.OK and self.next_animation_interval(result) is not None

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

    def _start_fetch(self, now, executor):
        self._fetch_future = executor.submit(self._run_fetch)
        self._fetch_started_at = now

    def _run_fetch(self):
        return self._normalize_result(self.fetch())

    def _should_start_fetch(self, now):
        return (
            self._fetch_future is None
            and self._timed_out_future is None
            and now >= self._next_fetch_at
        )

    def _poll_fetch(self, now):
        if self._fetch_future is None:
            return False

        if self._fetch_future.done():
            future = self._fetch_future
            self._fetch_future = None
            self._fetch_started_at = None
            try:
                result = future.result()
            except Exception as exc:
                return self._handle_fetch_error(now, exc)
            return self._handle_fetch_success(now, result)

        if self._fetch_started_at is None:
            return False

        if now - self._fetch_started_at < self.fetch_timeout:
            return False

        logger.warning("[%s] fetch() timed out after %ss", self.name, self.fetch_timeout)
        self._timed_out_future = self._fetch_future
        self._fetch_future = None
        self._fetch_started_at = None
        self._backoff_seconds = min(self._backoff_seconds * 2 + 30, 600)
        self._next_fetch_at = now + self.fetch_interval_seconds() + self._backoff_seconds
        return False

    def _cleanup_timed_out_fetch(self):
        if self._timed_out_future is None or not self._timed_out_future.done():
            return

        try:
            self._timed_out_future.result()
        except Exception:
            pass
        self._timed_out_future = None

    def _handle_fetch_success(self, now, result):
        self._backoff_seconds = 0
        self._next_fetch_at = now + self.fetch_interval_seconds()
        return self._store_success_result(result)

    def _handle_fetch_error(self, now, error):
        logger.error(
            "[%s] fetch() raised: %s",
            self.name,
            error,
            exc_info=(type(error), error, error.__traceback__),
        )
        self._backoff_seconds = min(self._backoff_seconds * 2 + 30, 600)
        self._next_fetch_at = now + self.fetch_interval_seconds() + self._backoff_seconds
        return self._store_error_result(error)

    def _store_error_result(self, error):
        error_result = PluginResult(
            lines=list(self._result.lines),
            status=PluginStatus.ERROR,
            error_message=str(error),
            payload=dict(self._result.payload),
        )
        return self._replace_result(error_result)

    def _store_success_result(self, result):
        if result.popups:
            self._pending_popups.extend(result.popups)
        return self._replace_result(result.without_popups())

    def _replace_result(self, new_result):
        changed = self._result_signature(new_result) != self._result_signature(self._result)
        self._result = new_result
        return changed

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

    def _advance_animation_if_due(self, now):
        interval = self.next_animation_interval(self._result)
        if not interval or interval <= 0:
            self._next_animation_time = None
            return False

        if not self.should_animate(self._result):
            self._next_animation_time = None
            return False

        if self._next_animation_time is None:
            self._next_animation_time = now + interval
            return False

        advanced = False
        while self._next_animation_time is not None and now >= self._next_animation_time:
            advanced = self.advance_animation(self._result) or advanced
            next_interval = self.next_animation_interval(self._result)
            if not next_interval or next_interval <= 0:
                self._next_animation_time = None
            else:
                self._next_animation_time += next_interval

        return advanced
