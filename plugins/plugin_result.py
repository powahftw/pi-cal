from copy import deepcopy
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any, Dict, List, Optional


class PluginStatus(Enum):
    LOADING = auto()
    OK = auto()
    STALE = auto()
    ERROR = auto()


@dataclass
class PluginResult:
    lines: List[str] = field(default_factory=list)
    popups: List[str] = field(default_factory=list)
    status: PluginStatus = PluginStatus.OK
    error_message: Optional[str] = None
    payload: Dict[str, Any] = field(default_factory=dict)

    def is_displayable(self):
        return self.status in (PluginStatus.OK, PluginStatus.STALE)

    def clone(self, popups=None):
        cloned_popups = self.popups if popups is None else popups
        return PluginResult(
            lines=list(self.lines),
            popups=list(cloned_popups),
            status=self.status,
            error_message=self.error_message,
            payload=deepcopy(self.payload),
        )

    def without_popups(self):
        return self.clone(popups=[])
