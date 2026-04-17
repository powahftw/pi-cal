import logging
import signal
import sys
import time
import uuid

from app_config import load_config, validate_config
from pi import Pi
from plugins.calendar import Calendar
from plugins.logreader import LogReader
from plugins.memused import MemUsed
from plugins.time import Time
from plugins.timestamp import Timestamp
from position import Position

logger = logging.getLogger(__name__)

RUNNING_ON_PI = False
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

def main():
    logging.basicConfig(filename='info.log', filemode='w', level = logging.DEBUG)
    config = load_config()

    plugin_classes = [Calendar, Timestamp, MemUsed]
    config = validate_config(config, plugin_classes)

    inky = InkyPHAT('black') if RUNNING_ON_PI else InkyMock()
    pi = Pi(inky, config)
    # 10 x 6 GRID
    upscale = config["UPSCALE"]
    TOP_HALF = Position.grid_to_pixels("FIRST_10", "FIRST_3", border = 1, upscale = upscale)
    BOTTOM = Position.grid_to_pixels("LAST_10", "LAST_2", border= 1, upscale = upscale)
    # BOTTOM_LEFT = Position.grid_to_pixels("FIRST_4", "LAST_2", border = 1, upscale = upscale)
    MIDDLE_LEFT = Position.grid_to_pixels("FIRST_4", "FROM_3_TO_4", border = 1, upscale = upscale)
    
    pi.register_plugin(Calendar, TOP_HALF)
    pi.register_plugin(Timestamp, BOTTOM)
    # pi.register_plugin(Time, BOTTOM_LEFT)
    pi.register_plugin(MemUsed, MIDDLE_LEFT)
    # pi.register_plugin(LogReader, MIDDLE_RIGHT)

    running = True

    def shutdown(signum, frame):
        nonlocal running
        logger.info("Shutting down on signal %s", signum)
        running = False
        pi.stop_plugins()

    signal.signal(signal.SIGINT, shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, shutdown)

    try:
        while running:
            logging.info("Checking updates")
            pi.maybe_update_and_refresh()
            time.sleep(config["SECONDS_BETWEEN_CHECKING_UPDATES"])
    finally:
        pi.stop_plugins()

    return 0


if __name__ == "__main__":
    sys.exit(main())
