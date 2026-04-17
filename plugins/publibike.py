import PIL
import requests
from PIL import ImageDraw

from .plugin import Plugin
from .plugin_result import PluginResult

PUBLIBIKE_API = "https://api.publibike.ch/v1/public/stations/{}"
BIKE_TYPE_ID = 1
EBIKE_TYPE_ID = 2


class PubliBike(Plugin):
    name = "PUBLIBIKE"
    fetch_interval = 60
    fetch_timeout = 10
    required_config_keys = ("PUBLIBIKE_STATION_ID",)

    @classmethod
    def validate_config(cls, config):
        station_id = config.get("PUBLIBIKE_STATION_ID")
        threshold = config.get("PUBLIBIKE_LOW_THRESHOLD", 2)

        if not isinstance(station_id, int) or station_id <= 0:
            raise ValueError("PUBLIBIKE_STATION_ID must be a positive integer")
        if not isinstance(threshold, int) or threshold < 0:
            raise ValueError("PUBLIBIKE_LOW_THRESHOLD must be a non-negative integer")

    def __init__(self, position, config):
        super(PubliBike, self).__init__(position, config)
        self.station_id = config["PUBLIBIKE_STATION_ID"]
        self.low_threshold = config.get("PUBLIBIKE_LOW_THRESHOLD", 2)
        self._was_low = bool(self._result.payload.get("is_low", False))

    def fetch(self):
        response = requests.get(
            PUBLIBIKE_API.format(self.station_id),
            timeout=self.fetch_timeout,
        )
        response.raise_for_status()
        station = response.json()

        state = station.get("state") or {}
        station_name = _shorten(station.get("name") or "Station {}".format(self.station_id), 18)
        vehicles = station.get("vehicles") or []
        bikes = sum(1 for vehicle in vehicles if (vehicle.get("type") or {}).get("id") == BIKE_TYPE_ID)
        ebikes = sum(1 for vehicle in vehicles if (vehicle.get("type") or {}).get("id") == EBIKE_TYPE_ID)
        total = bikes + ebikes
        is_low = total < self.low_threshold

        lines = [
            "Bike {} Ebike {}".format(bikes, ebikes),
            station_name,
        ]
        payload = {
            "station_name": station_name,
            "bikes": bikes,
            "ebikes": ebikes,
            "is_low": is_low,
            "state_name": state.get("name", "Active"),
            "state_id": state.get("id", 1),
        }

        popups = []
        if payload["state_id"] == 1 and is_low and not self._was_low:
            popups.append("PubliBike low: {} total at {}".format(total, station_name))

        self._was_low = is_low if payload["state_id"] == 1 else False
        return PluginResult(lines=lines, popups=popups, payload=payload)

    def render_content(self, result):
        payload = result.payload
        if payload.get("state_id", 1) != 1:
            return self.render_lines(
                [
                    "Station {}".format(payload.get("state_name", "Offline")),
                    payload.get("station_name", "PubliBike"),
                ]
            )

        _, _, max_width, max_height = self.position.get_content_box()
        image = PIL.Image.new("P", (max_width, max_height), self.TEXT_BACKGROUND_COLOR)
        draw = ImageDraw.Draw(image)
        font = self._get_font(self.base_font_size)
        small_font = self._get_font(max(self.base_font_size - 2, 8))

        icon_top = 5
        bike_left = 6
        self._draw_bike_icon(draw, bike_left, icon_top)
        bike_text = str(payload.get("bikes", 0))
        bike_text_x = bike_left + 24
        draw.text((bike_text_x, 2), bike_text, font=font, fill=self.TEXT_COLOR)

        bolt_left = bike_text_x + 28
        self._draw_bolt_icon(draw, bolt_left, icon_top)
        ebike_text = str(payload.get("ebikes", 0))
        draw.text((bolt_left + 14, 2), ebike_text, font=font, fill=self.TEXT_COLOR)

        station_name = payload.get("station_name", "PubliBike")
        draw.text((4, max_height - 16), station_name, font=small_font, fill=self.TEXT_COLOR)
        return image

    def _draw_bike_icon(self, draw, left, top):
        wheel_radius = 4
        draw.ellipse((left, top + 8, left + 8, top + 16), outline=self.TEXT_COLOR)
        draw.ellipse((left + 14, top + 8, left + 22, top + 16), outline=self.TEXT_COLOR)
        draw.line((left + 4, top + 12, left + 10, top + 6), fill=self.TEXT_COLOR)
        draw.line((left + 10, top + 6, left + 14, top + 12), fill=self.TEXT_COLOR)
        draw.line((left + 10, top + 6, left + 8, top + 12), fill=self.TEXT_COLOR)
        draw.line((left + 8, top + 12, left + 18, top + 12), fill=self.TEXT_COLOR)
        draw.line((left + 14, top + 12, left + 18, top + 4), fill=self.TEXT_COLOR)
        draw.line((left + 18, top + 4, left + 22, top + 4), fill=self.TEXT_COLOR)

    def _draw_bolt_icon(self, draw, left, top):
        draw.polygon(
            (
                (left + 6, top),
                (left + 1, top + 10),
                (left + 6, top + 10),
                (left + 3, top + 18),
                (left + 12, top + 6),
                (left + 7, top + 6),
            ),
            outline=self.TEXT_COLOR,
            fill=self.TEXT_COLOR,
        )


def _shorten(text, max_length):
    if len(text) <= max_length:
        return text
    return text[: max_length - 2] + ".."
