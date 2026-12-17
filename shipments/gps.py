from datetime import timedelta

from django.utils import timezone


GPS_STALE_AFTER = timedelta(seconds=90)


def gps_location_payload(location):
    if location is None:
        return None
    age = timezone.now() - location.recorded_at
    return {
        "latitude": str(location.latitude),
        "longitude": str(location.longitude),
        "accuracy": str(location.accuracy),
        "recorded_at": timezone.localtime(location.recorded_at).isoformat(),
        "is_stale": age > GPS_STALE_AFTER,
    }


def shipment_live_state(shipment):
    latest = None
    session = None
    if shipment.driver_id:
        latest = (
            shipment.gps_locations.filter(driver_id=shipment.driver_id)
            .order_by("-recorded_at", "-pk")
            .first()
        )
        session = shipment.driver_tracking_sessions.filter(
            driver_id=shipment.driver_id, stopped_at__isnull=True
        ).first()
    latest_activity = latest.recorded_at if latest is not None else (
        session.started_at if session is not None else None
    )
    active = (
        session is not None
        and latest_activity is not None
        and timezone.now() - latest_activity <= GPS_STALE_AFTER
    )
    return {
        "live_location": gps_location_payload(latest),
        "tracking_active": active,
    }
