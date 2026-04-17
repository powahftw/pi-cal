from .plugin import Plugin
import shutil
from .plugin_result import PluginResult


class MemUsed(Plugin):
    name = "MEMORY USED"
    fetch_interval = 60

    def fetch(self):
        total, used, free = shutil.disk_usage(__file__)
        return PluginResult(lines=[f"{int(used / total * 100)}% - {int(free / (2**30))}Gb"])
