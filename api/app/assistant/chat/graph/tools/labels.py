# What the user sees while a read tool runs; `{}` takes the tool's main argument
TOOL_LABELS = {
    "get_farm_snapshot": "Water, crab logs and forecast",
    "get_current_water": "Water sensors · now",
    "get_water_history": "Sensor logs · last {} h",
    "get_water_thresholds": "Water safe ranges",
    "list_crab_logs": "Crab logs · {}",
    "get_growth_forecast": "Growth forecast · {}",
    "get_feeding_overview": "Feeding schedules and cages",
    "get_device_status": "Devices · connection",
}


def to_tool_label(name: str, args: dict) -> str | None:
    """The source label for a read tool, or None for tools that read nothing (the propose tools)."""
    template = TOOL_LABELS.get(name)
    if template is None:
        return None
    subject = {
        "get_water_history": args.get("hours", 24),
        "list_crab_logs": args.get("crab") or (f"batch {args['batch_id']}" if args.get("batch_id") else "all crabs"),
        "get_growth_forecast": args.get("crab") or "all crabs",
    }.get(name, "")
    return template.format(subject)
