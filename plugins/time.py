from .plugin import Plugin
import logging
from datetime import datetime
from .plugin_result import PluginResult


logger = logging.getLogger(__name__)

class Time(Plugin):
    name = "TIME"
    fetch_interval = 10

    def fetch(self):
        now = datetime.now()
        current_time = f"{now.hour}:{now.minute:02}"
        logger.info("Current time is %s", current_time)
        return PluginResult(lines=[current_time])
