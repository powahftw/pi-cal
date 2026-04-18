from .plugin import Plugin
from .plugin_result import PluginResult

class LogReader(Plugin):
    name = "LOG READER"
    fetch_interval = 15

    def __init__(self, position, config):
        super(LogReader, self).__init__(position, config)
        self.log_file_path = config["LOG_PATH"]

    def fetch(self):
        with open(self.log_file_path, "r", encoding="utf-8") as log_file:
            lines = log_file.read().splitlines()
        return PluginResult(lines=[lines[-1] if lines else "(empty log)"])
