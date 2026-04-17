from .plugin import Plugin
from datetime import datetime
from .plugin_result import PluginResult


class Timestamp(Plugin):
    name = "TIMESTAMP"
    INCLUDE_TIME = True
    fetch_interval = 30

    def fetch(self):
        current_date = datetime.today().strftime("%Y-%m-%d") 
        if self.INCLUDE_TIME:
            now = datetime.now()
            current_time = f"{now.hour}:{now.minute:02}"
            current_date += f" {current_time}"
        return PluginResult(lines=[current_date])
