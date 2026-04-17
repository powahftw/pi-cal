from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from .plugin import Plugin
from .plugin_result import PluginResult

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
BAD_WEATHER_CODES = {
    51: "Drizzle",
    53: "Drizzle",
    55: "Drizzle",
    56: "Frz Drizzle",
    57: "Frz Drizzle",
    61: "Rain",
    63: "Rain",
    65: "Heavy Rain",
    66: "Frz Rain",
    67: "Frz Rain",
    71: "Snow",
    73: "Snow",
    75: "Heavy Snow",
    77: "Snow",
    80: "Showers",
    81: "Showers",
    82: "Heavy Showers",
    85: "Snow Showers",
    86: "Snow Showers",
    95: "Storm",
    96: "Hail",
    99: "Hail",
}
WEATHER_LABELS = {
    0: "Clear",
    1: "Sunny",
    2: "Cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Fog",
    **BAD_WEATHER_CODES,
}
WARNING_LEADS = (
    (60, "1h"),
    (30, "30m"),
)
WARNING_WINDOW_MINUTES = 8


class Weather(Plugin):
    name = "WEATHER"
    fetch_interval = 300
    fetch_timeout = 15
    required_config_keys = ("WEATHER_LATITUDE", "WEATHER_LONGITUDE")

    @classmethod
    def validate_config(cls, config):
        _require_number(config, "WEATHER_LATITUDE")
        _require_number(config, "WEATHER_LONGITUDE")

        timezone = config.get("WEATHER_TIMEZONE", "auto")
        if not isinstance(timezone, str) or not timezone.strip():
            raise ValueError("WEATHER_TIMEZONE must be a non-empty string")

    def __init__(self, position, config):
        super(Weather, self).__init__(position, config)
        self.latitude = config["WEATHER_LATITUDE"]
        self.longitude = config["WEATHER_LONGITUDE"]
        self.timezone = config.get("WEATHER_TIMEZONE", "auto")
        self._warned_events = set()

    def fetch(self):
        response = requests.get(
            OPEN_METEO_URL,
            params={
                "latitude": self.latitude,
                "longitude": self.longitude,
                "timezone": self.timezone,
                "current": "temperature_2m,weather_code",
                "minutely_15": "weather_code",
                "forecast_minutely_15": 96,
            },
            timeout=self.fetch_timeout,
        )
        response.raise_for_status()
        data = response.json()

        current = data["current"]
        current_code = int(current["weather_code"])
        current_temperature = round(current["temperature_2m"])
        now = _resolve_now(current.get("time"), self.timezone)
        windows = _group_bad_weather_windows(
            data["minutely_15"]["time"],
            data["minutely_15"]["weather_code"],
        )
        popups = self._build_popups(windows, now)
        next_window = windows[0] if windows else None

        lines = [
            "{} {}C".format(_label_for_code(current_code), current_temperature),
            _format_next_window(next_window),
        ]
        payload = {
            "current_code": current_code,
            "current_temperature": current_temperature,
            "next_window": next_window,
        }
        return PluginResult(lines=lines, popups=popups, payload=payload)

    def _build_popups(self, windows, now):
        fresh_keys = set()
        popups = []

        for window in windows:
            start_at = datetime.fromisoformat(window["start"])
            minutes_until = (start_at - now).total_seconds() / 60.0
            if minutes_until < -WARNING_WINDOW_MINUTES:
                continue

            for lead_minutes, label in WARNING_LEADS:
                key = (window["start"], lead_minutes)
                if key in self._warned_events:
                    fresh_keys.add(key)
                    continue

                if abs(minutes_until - lead_minutes) <= WARNING_WINDOW_MINUTES:
                    popups.append(
                        "Bike weather {}: {} {}".format(
                            label,
                            window["label"],
                            start_at.strftime("%H:%M"),
                        )
                    )
                    fresh_keys.add(key)

        self._warned_events = fresh_keys
        return popups


def _group_bad_weather_windows(time_values, code_values):
    windows = []
    active = None

    for iso_timestamp, raw_code in zip(time_values, code_values):
        code = int(raw_code)
        if code not in BAD_WEATHER_CODES:
            if active is not None:
                windows.append(active)
                active = None
            continue

        label = BAD_WEATHER_CODES[code]
        if active is None:
            active = {
                "start": iso_timestamp,
                "end": iso_timestamp,
                "label": label,
                "severity": _severity_for_code(code),
            }
            continue

        active["end"] = iso_timestamp
        severity = _severity_for_code(code)
        if severity > active["severity"]:
            active["severity"] = severity
            active["label"] = label

    if active is not None:
        windows.append(active)

    for window in windows:
        window.pop("severity", None)

    return windows


def _severity_for_code(code):
    if code in {95, 96, 99}:
        return 4
    if code in {66, 67, 71, 73, 75, 77, 85, 86}:
        return 3
    if code in {65, 82}:
        return 2
    return 1


def _label_for_code(code):
    return WEATHER_LABELS.get(code, "Code {}".format(code))


def _format_next_window(window):
    if not window:
        return "Bike ok 24h"
    return "{} {}".format(
        window["label"],
        datetime.fromisoformat(window["start"]).strftime("%H:%M"),
    )


def _require_number(config, key):
    value = config.get(key)
    if not isinstance(value, (int, float)):
        raise ValueError("{} must be a number".format(key))


def _resolve_now(current_time, timezone_name):
    if isinstance(current_time, str):
        try:
            return datetime.fromisoformat(current_time)
        except ValueError:
            pass

    if timezone_name and timezone_name != "auto":
        try:
            return datetime.now(ZoneInfo(timezone_name)).replace(tzinfo=None)
        except Exception:
            pass

    return datetime.now()
