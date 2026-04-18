import sys
import types
from datetime import datetime, timedelta, timezone

if "iso8601" not in sys.modules:
    iso8601_module = types.ModuleType("iso8601")
    iso8601_module.parse_date = datetime.fromisoformat
    sys.modules["iso8601"] = iso8601_module

from plugins.calendar import format_event


def test_format_event_uses_end_timedelta_for_ongoing_events():
    now = datetime.now(timezone.utc)
    event = {
        "summary": "Standup",
        "start": {"dateTime": (now - timedelta(minutes=5)).isoformat()},
        "end": {"dateTime": (now + timedelta(minutes=10)).isoformat()},
    }

    formatted = format_event(event)

    assert formatted.endswith("LEFT : Standup")
    assert "10M LEFT" in formatted or "9M LEFT" in formatted
