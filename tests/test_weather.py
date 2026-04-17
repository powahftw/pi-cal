from datetime import datetime, timedelta

from plugins.weather import Weather
from position import Position


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.status_code = 200

    def json(self):
        return self.payload

    def raise_for_status(self):
        return None


def make_config(tmp_path):
    return {
        "UPSCALE": 1,
        "SECONDS_BETWEEN_CHECKING_UPDATES": 1,
        "SECONDS_BETWEEN_POPUPS": 1,
        "PLUGIN_CACHE_DIR": str(tmp_path),
        "WEATHER_LATITUDE": 12.34,
        "WEATHER_LONGITUDE": 56.78,
        "WEATHER_TIMEZONE": "UTC",
    }


def test_weather_groups_bad_windows_and_fires_popup_once(monkeypatch, tmp_path):
    now = datetime.now().replace(second=0, microsecond=0)
    start = now + timedelta(minutes=60)
    forecast_times = [
        (start + timedelta(minutes=offset)).isoformat(timespec="minutes")
        for offset in (0, 15, 30, 45)
    ]
    forecast_codes = [61, 61, 0, 0]

    payload = {
        "current": {
            "time": now.isoformat(timespec="minutes"),
            "temperature_2m": 14.2,
            "weather_code": 2,
        },
        "minutely_15": {
            "time": forecast_times,
            "weather_code": forecast_codes,
        },
    }

    monkeypatch.setattr(
        "plugins.weather.requests.get",
        lambda *args, **kwargs: FakeResponse(payload),
    )

    plugin = Weather(Position(0, 0, 80, 30), make_config(tmp_path))
    first = plugin.fetch()
    second = plugin.fetch()

    assert first.lines[0] == "Cloudy 14C"
    assert first.lines[1].startswith("Rain ")
    assert first.popups == ["Bike weather 1h: Rain {}".format(start.strftime("%H:%M"))]
    assert second.popups == []
