from .plugin import Plugin
import logging
from datetime import datetime
from .plugin_result import PluginResult


logging = logging.getLogger(__name__)

class Time(Plugin):
    name = "TIME"
    fetch_interval = 10

    def fetch(self):
        now = datetime.now()
        current_time = f"{now.hour}:{now.minute:02}"
        logging.info(f"Current time is {current_time}")
        return PluginResult(lines=[current_time])
