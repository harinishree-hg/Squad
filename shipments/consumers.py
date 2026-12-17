from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .models import Shipment


class ShipmentTrackingConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.tracking_id = self.scope["url_route"]["kwargs"]["tracking_id"]
        exists = await database_sync_to_async(
            Shipment.objects.filter(tracking_id__iexact=self.tracking_id).exists
        )()
        if not exists:
            await self.close(code=4404)
            return
        self.group_name = f"shipment_{self.tracking_id.lower()}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def shipment_update(self, event):
        await self.send_json(event["payload"])

    async def gps_location(self, event):
        await self.send_json(event["payload"])

    async def tracking_state(self, event):
        await self.send_json(event["payload"])
