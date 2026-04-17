import logging
import os
import signal
import sys
import threading
import time
import uuid

from app_config import load_config, validate_config
from pi import Pi
from plugins.calendar import Calendar
from plugins.logreader import LogReader
from plugins.memused import MemUsed
from plugins.publibike import PubliBike
from plugins.time import Time
from plugins.timestamp import Timestamp
from plugins.weather import Weather
from position import Position
from remote_config import RemoteConfigWatcher

logger = logging.getLogger(__name__)

RUNNING_ON_PI = os.getenv("PI_CAL_RUNNING_ON_PI", "").lower() in {"1", "true", "yes"}
if RUNNING_ON_PI:
    from inky import InkyPHAT
else:
    # Inky library works nicely only on the pi.
    # For testing locally we use a Mock which mimick the Inky class but save to img/ instead of displaying it them.
    class InkyMock():
        WIDTH, HEIGHT = 212, 104
        WHITE, BLACK = 0, 1
        def __init__(self):
            self.times = 0

        def set_image(self, screen):
            self.screen = screen

        def show(self):
            filename = f"img/{self.times}-{uuid.uuid4().hex}.png"
            if self.screen:
                self.screen.save(filename)
                self.times += 1

# 212x104 

PLUGIN_REGISTRY = {
    "calendar": Calendar,
    "timestamp": Timestamp,
    "time": Time,
    "memused": MemUsed,
    "logreader": LogReader,
    "weather": Weather,
    "publibike": PubliBike,
}

DEFAULT_LAYOUTS = {
    "calendar": {"x": "FIRST_10", "y": "FIRST_3", "border": 1},
    "timestamp": {"x": "LAST_10", "y": "LAST_2", "border": 1},
    "time": {"x": "FIRST_4", "y": "LAST_2", "border": 1},
    "memused": {"x": "FIRST_4", "y": "FROM_3_TO_4", "border": 1},
    "weather": {"x": "FIRST_4", "y": "FROM_3_TO_4", "border": 1},
    "publibike": {"x": "LAST_6", "y": "FROM_3_TO_4", "border": 1},
    "logreader": {"x": "LAST_6", "y": "FROM_3_TO_4", "border": 1},
}


def build_validated_config(raw_config):
    enabled_aliases = resolve_enabled_plugin_aliases(raw_config)
    plugin_classes = [PLUGIN_REGISTRY[alias] for alias in enabled_aliases]
    config = validate_config(raw_config, plugin_classes)
    RemoteConfigWatcher.validate_settings(config)
    return config


def resolve_enabled_plugin_aliases(config):
    aliases = list(config.get("ENABLED_PLUGINS", []))
    unknown = [alias for alias in aliases if alias not in PLUGIN_REGISTRY]
    if unknown:
        raise ValueError("Unknown plugin aliases in ENABLED_PLUGINS: {}".format(", ".join(unknown)))
    return aliases


def build_position(config, alias):
    layout = dict(DEFAULT_LAYOUTS[alias])
    overrides = (config.get("PLUGIN_LAYOUT") or {}).get(alias, {})
    if overrides:
        layout.update(overrides)
    return Position.grid_to_pixels(
        layout["x"],
        layout["y"],
        border=layout.get("border", 1),
        upscale=config["UPSCALE"],
        z_index=layout.get("z_index", 0),
    )


def main():
    logging.basicConfig(filename='info.log', filemode='w', level = logging.DEBUG)
    config_path = os.getenv("PI_CAL_CONFIG_PATH", "config.json")
    config = build_validated_config(load_config(config_path))

    inky = InkyPHAT('black') if RUNNING_ON_PI else InkyMock()
    pi = Pi(inky, config)
    running = True
    restart_requested = threading.Event()

    for alias in resolve_enabled_plugin_aliases(config):
        pi.register_plugin(PLUGIN_REGISTRY[alias], build_position(config, alias))

    watcher = RemoteConfigWatcher(
        config=config,
        config_path=config_path,
        validate_config=build_validated_config,
        request_restart=restart_requested.set,
    )
    watcher.start()

    def shutdown(signum, frame):
        nonlocal running
        logger.info("Shutting down on signal %s", signum)
        running = False

    signal.signal(signal.SIGINT, shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, shutdown)

    try:
        while running and not restart_requested.is_set():
            logging.info("Checking updates")
            pi.maybe_update_and_refresh()
            time.sleep(config["SECONDS_BETWEEN_CHECKING_UPDATES"])
    finally:
        pi.stop_plugins()
        watcher.stop()

    if restart_requested.is_set():
        logger.info("Restarting after remote config update")
        os.execv(sys.executable, [sys.executable] + sys.argv)

    return 0


if __name__ == "__main__":
    sys.exit(main())
