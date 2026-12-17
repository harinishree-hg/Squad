from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer

from .gps import shipment_live_state


def shipment_group_name(tracking_id):
    return f"shipment_{tracking_id.lower()}"


def broadcast_tracking_state(shipment, *, active):
    async_to_sync(get_channel_layer().group_send)(
        shipment_group_name(shipment.tracking_id),
        {
            "type": "tracking.state",
            "payload": {
                "event": "tracking_state",
                "tracking_id": shipment.tracking_id,
                "tracking_active": active,
                **shipment_live_state(shipment),
            },
        },
    )


def broadcast_gps_location(shipment, payload):
    async_to_sync(get_channel_layer().group_send)(
        shipment_group_name(shipment.tracking_id),
        {"type": "gps.location", "payload": payload},
    )
