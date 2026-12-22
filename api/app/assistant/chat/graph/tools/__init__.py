from .crab_tools import get_growth_forecast, list_crab_logs
from .device_tools import get_device_status
from .feeding_tools import (
    get_feeding_overview,
    propose_cage_switch,
    propose_feed,
    propose_schedule_switch,
)
from .labels import TOOL_LABELS, to_tool_label
from .shared import to_farm_clock
from .snapshot_tools import (
    FarmSnapshot,
    FarmSnapshots,
    SnapshotError,
    build_farm_snapshot,
    get_farm_snapshot,
)
from .water_tools import (
    get_current_water,
    get_water_history,
    get_water_thresholds,
)

READ_TOOLS = [
    get_farm_snapshot,
    get_current_water,
    get_water_history,
    get_water_thresholds,
    list_crab_logs,
    get_growth_forecast,
    get_feeding_overview,
    get_device_status,
]
PROPOSE_TOOLS = [propose_feed, propose_schedule_switch, propose_cage_switch]
CHART_TOOLS = [get_current_water, get_water_history, list_crab_logs, get_growth_forecast]
CHART_TOOL_NAMES = frozenset(chart_tool.name for chart_tool in CHART_TOOLS)
TOOLS = [*READ_TOOLS, *PROPOSE_TOOLS]

__all__ = [
    "CHART_TOOL_NAMES",
    "CHART_TOOLS",
    "PROPOSE_TOOLS",
    "READ_TOOLS",
    "TOOL_LABELS",
    "TOOLS",
    "FarmSnapshot",
    "FarmSnapshots",
    "SnapshotError",
    "build_farm_snapshot",
    "to_farm_clock",
    "to_tool_label",
]
