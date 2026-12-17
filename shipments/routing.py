from django.urls import re_path

from .consumers import ShipmentTrackingConsumer

websocket_urlpatterns = [
    re_path(
        r"^ws/shipments/(?P<tracking_id>PT[0-9]{4,})/$",
        ShipmentTrackingConsumer.as_asgi(),
    ),
]
