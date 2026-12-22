from dataclasses import dataclass
from datetime import datetime

from sqlmodel import select

from app.core.audit import (
    ActorType,
    AuditEvents,
    AuditServices,
    Outcome,
    Severity,
)
from app.core.database import SessionFactory
from ..schemas import DeviceName


@dataclass(slots=True, frozen=True)
class DeviceAudit:
    connected: str
    disconnected: str
    label: str


@dataclass(slots=True, frozen=True)
class DeviceConnectionChange:
    """The last time the worker saw a device connect or disconnect."""

    is_connected: bool
    occurred_at: datetime


DEVICE_AUDITS: dict[DeviceName, DeviceAudit] = {
    "scale": DeviceAudit("scale.connected", "scale.disconnected", "Crab scale"),
    "water_sensors": DeviceAudit("water_sensor.connected", "water_sensor.disconnected", "Water sensors"),
    "feeder": DeviceAudit("feeder.connected", "feeder.disconnected", "Feeder"),
}


class DevicePresenceServices:
    """Audits devices connecting and disconnecting."""

    def __init__(self, audit: AuditServices | None = None, session_factory=SessionFactory):
        self.audit = audit or AuditServices(service="worker")
        self.session_factory = session_factory

    def last_change(self, device: DeviceName) -> DeviceConnectionChange | None:
        actions = DEVICE_AUDITS[device]
        with self.session_factory() as db:
            event = db.exec(
                select(AuditEvents.action, AuditEvents.occurred_at)
                .where(AuditEvents.action.in_((actions.connected, actions.disconnected)))
                .order_by(AuditEvents.occurred_at.desc())
                .limit(1)
            ).first()
        if event is None:
            return None
        action, occurred_at = event
        return DeviceConnectionChange(is_connected=action == actions.connected, occurred_at=occurred_at)

    def last_changes(self) -> dict[DeviceName, DeviceConnectionChange]:
        return {device: change for device in DEVICE_AUDITS if (change := self.last_change(device))}

    def last_known_connection(self, device: DeviceName) -> bool | None:
        """The last audited state, so a restarted worker doesn't audit the same state again."""
        change = self.last_change(device)
        return change.is_connected if change else None

    def record(self, device: DeviceName, is_connected: bool, last_seen_at: datetime | None) -> None:
        actions = DEVICE_AUDITS[device]
        self.audit.record(
            action=actions.connected if is_connected else actions.disconnected,
            outcome=Outcome.SUCCESS,
            severity=Severity.INFO if is_connected else Severity.WARNING,
            actor_type=ActorType.SYSTEM,
            target_type="device",
            target_label=actions.label,
            changes={"last_seen_at": last_seen_at.isoformat() if last_seen_at else None},
        )
