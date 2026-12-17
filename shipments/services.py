from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import (
    Driver,
    DriverTrackingSession,
    Shipment,
    ShipmentStatus,
    ShipmentTrackingHistory,
)

STATUS_TRANSITIONS = {
    ShipmentStatus.PENDING: {ShipmentStatus.PICKED_UP, ShipmentStatus.DELAYED},
    ShipmentStatus.PICKED_UP: {ShipmentStatus.IN_TRANSIT, ShipmentStatus.DELAYED},
    ShipmentStatus.IN_TRANSIT: {
        ShipmentStatus.OUT_FOR_DELIVERY,
        ShipmentStatus.DELAYED,
    },
    ShipmentStatus.OUT_FOR_DELIVERY: {
        ShipmentStatus.DELIVERED,
        ShipmentStatus.DELAYED,
    },
    ShipmentStatus.DELAYED: {
        ShipmentStatus.PICKED_UP,
        ShipmentStatus.IN_TRANSIT,
        ShipmentStatus.OUT_FOR_DELIVERY,
        ShipmentStatus.DELIVERED,
    },
    ShipmentStatus.DELIVERED: set(),
}


def set_shipment_status(shipment, *, status, location, remarks):
    if status not in ShipmentStatus.values:
        raise ValidationError("Select a valid shipment status.")
    if status != shipment.status and status not in STATUS_TRANSITIONS[shipment.status]:
        raise ValidationError(
            f"A shipment cannot move from {shipment.status} to {status}."
        )

    with transaction.atomic():
        previous_status = shipment.status
        previous_location = shipment.current_location
        shipment.status = status
        shipment.current_location = location
        shipment.save(update_fields=["status", "current_location", "updated_at"])
        if (
            status != previous_status
            or location != previous_location
            or remarks.strip()
        ):
            ShipmentTrackingHistory.objects.create(
                shipment=shipment,
                previous_status=previous_status,
                new_status=status,
                location=location,
                remarks=remarks.strip(),
            )
    return shipment


def stop_active_tracking(shipment=None, driver=None):
    if shipment is None and driver is None:
        raise ValueError("A shipment or driver is required to stop tracking.")
    sessions = DriverTrackingSession.objects.filter(stopped_at__isnull=True)
    if shipment is not None:
        sessions = sessions.filter(shipment=shipment)
    if driver is not None:
        sessions = sessions.filter(driver=driver)
    return sessions.update(stopped_at=timezone.now()) > 0
