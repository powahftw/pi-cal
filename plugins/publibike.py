import PIL
import requests
from PIL import ImageDraw

from display_palette import new_palette_image
from .plugin import Plugin
from .plugin_result import PluginResult

PUBLIBIKE_API_ALL = "https://rest.publibike.ch/v1/public/all/stations"
BIKE_TYPE_ID = 1
EBIKE_TYPE_ID = 2
SOURCE_PUBLIBIKE = "publibike"
SOURCE_VELOSPOT = "velospot"


class PubliBike(Plugin):
    name = "PUBLIBIKE"
    fetch_interval = 300
    fetch_timeout = 10
    required_config_keys = ("PUBLIBIKE_STATION_ID",)

    @classmethod
    def validate_config(cls, config):
        station_id = config.get("PUBLIBIKE_STATION_ID")
        threshold = config.get("PUBLIBIKE_LOW_THRESHOLD", 2)
        source = config.get("PUBLIBIKE_STATION_SOURCE", SOURCE_PUBLIBIKE)

        if not isinstance(station_id, (int, str)) or not str(station_id).strip():
            raise ValueError("PUBLIBIKE_STATION_ID must be a non-empty string or integer")
        if not isinstance(threshold, int) or threshold < 0:
            raise ValueError("PUBLIBIKE_LOW_THRESHOLD must be a non-negative integer")
        if source not in {SOURCE_PUBLIBIKE, SOURCE_VELOSPOT}:
            raise ValueError("PUBLIBIKE_STATION_SOURCE must be 'publibike' or 'velospot'")

    def __init__(self, position, config):
        super(PubliBike, self).__init__(position, config)
        self.station_id = str(config["PUBLIBIKE_STATION_ID"]).strip()
        self.station_source = config.get("PUBLIBIKE_STATION_SOURCE", SOURCE_PUBLIBIKE)
        self.low_threshold = config.get("PUBLIBIKE_LOW_THRESHOLD", 2)
        self._was_low = bool(self._result.payload.get("is_low", False))

    def fetch(self):
        response = requests.get(
            PUBLIBIKE_API_ALL,
            headers={"Accept": "application/json"},
            timeout=self.fetch_timeout,
        )
        response.raise_for_status()
        station = self._find_station(response.json())

        if self.station_source == SOURCE_VELOSPOT:
            station_name = _shorten(
                station.get("station_name") or "Station {}".format(self.station_id),
                18,
            )
            bikes = _to_int(station.get("totalNonElectricalBike"))
            ebikes = _to_int(station.get("totalElectricalBike"))
            state_name = "Active" if _to_int(station.get("totalBike")) > 0 else "Empty"
            state_id = 1 if state_name == "Active" else 0
        else:
            state = station.get("state") or {}
            station_name = _shorten(station.get("name") or "Station {}".format(self.station_id), 18)
            vehicles = station.get("vehicles") or []
            ebikes = sum(1 for vehicle in vehicles if _is_ebike(vehicle))
            bikes = len(vehicles) - ebikes
            state_name = state.get("name", "Active")
            state_id = state.get("id", 1)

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
            "state_name": state_name,
            "state_id": state_id,
        }

        popups = []
        if payload["state_id"] == 1 and is_low and not self._was_low:
            popups.append("PubliBike low: {} total at {}".format(total, station_name))

        self._was_low = is_low if payload["state_id"] == 1 else False
        return PluginResult(lines=lines, popups=popups, payload=payload)

    def _find_station(self, payload):
        if self.station_source == SOURCE_VELOSPOT:
            stations = ((payload or {}).get("velospot") or {}).get("responseData") or []
            for station in stations:
                if str(station.get("station_id") or "").strip() == self.station_id:
                    return station
        else:
            stations = ((payload or {}).get("publibike") or {}).get("stations") or []
            for station in stations:
                if str(station.get("id") or "").strip() == self.station_id:
                    return station

        raise ValueError(
            "Station not found in PubliBike API response: {}:{}".format(
                self.station_source,
                self.station_id,
            )
        )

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
        image = new_palette_image((max_width, max_height), self.TEXT_BACKGROUND_COLOR)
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


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _is_ebike(vehicle):
    type_data = vehicle.get("type") or {}
    name = str(type_data.get("name") or "").strip().lower()
    type_id = type_data.get("id")
    return type_id == EBIKE_TYPE_ID or "e-bike" in name or name in {"ebike", "e_bike"}
