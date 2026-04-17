from plugins.publibike import PubliBike
from position import Position


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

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
        "PUBLIBIKE_STATION_ID": 1234,
        "PUBLIBIKE_STATION_SOURCE": "publibike",
        "PUBLIBIKE_LOW_THRESHOLD": 3,
    }


def test_publibike_counts_bikes_and_fires_threshold_popup_once(monkeypatch, tmp_path):
    station_payload = {
        "publibike": {
            "stations": [
                {
                    "id": 1234,
                    "name": "Example Station",
                    "state": {"id": 1, "name": "Active"},
                    "vehicles": [
                        {"type": {"id": 1, "name": "Bike"}},
                        {"type": {"id": 2, "name": "E-Bike"}},
                    ],
                }
            ]
        }
    }

    monkeypatch.setattr(
        "plugins.publibike.requests.get",
        lambda *args, **kwargs: FakeResponse(station_payload),
    )

    plugin = PubliBike(Position(0, 0, 90, 30), make_config(tmp_path))
    first = plugin.fetch()
    second = plugin.fetch()

    assert first.payload["bikes"] == 1
    assert first.payload["ebikes"] == 1
    assert first.popups == ["PubliBike low: 2 total at Example Station"]
    assert second.popups == []

    image = plugin.render(first)
    assert image.size == (90, 30)
    histogram = image.histogram()
    assert histogram[0] > 0
    assert histogram[1] > 0
