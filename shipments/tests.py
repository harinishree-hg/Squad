from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.urls import reverse

from papertrail.asgi import application
from .models import Branch, Shipment, ShipmentStatus, ShipmentTrackingHistory


class ShipmentWorkflowTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="paperadmin", password="safe-test-password", is_staff=True
        )
        self.client.force_login(self.admin)
        self.source = Branch.objects.create(name="Scranton", city="Scranton", code="SCR")
        self.destination = Branch.objects.create(
            name="New York", city="New York", code="NYC"
        )

    def shipment_data(self, **overrides):
        values = {
            "sender_name": "Michael Scott",
            "receiver_name": "Pam Beesly",
            "source_branch": self.source.pk,
            "destination_branch": self.destination.pk,
            "description": "Copy paper",
            "package_type": "Paper carton",
            "package_weight": "12.50",
            "shipment_date": "2026-12-17",
            "expected_delivery_date": "2026-12-24",
            "status": ShipmentStatus.PENDING,
            "current_location": "Scranton branch",
            "remarks": "Ready for dispatch",
        }
        return {**values, **overrides}

    def create_shipment(self):
        response = self.client.post(
            reverse("shipment-create"), self.shipment_data(), follow=True
        )
        self.assertEqual(response.status_code, 200)
        return Shipment.objects.get()

    def post_status(self, shipment, status, location):
        return self.client.post(
            reverse("shipment-status", args=[shipment.tracking_id]),
            {"status": status, "current_location": location, "remarks": f"At {location}"},
        )

    def test_staff_login_and_dashboard_statistics_use_database(self):
        self.client.logout()
        response = self.client.post(
            reverse("login"), {"username": "paperadmin", "password": "safe-test-password"}
        )
        self.assertRedirects(response, reverse("dashboard"))
        shipment = self.create_shipment()
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["stats"]["total"], 1)
        self.assertEqual(response.context["stats"]["pending"], 1)
        self.assertTrue(shipment.tracking_id.startswith("PT"))

    def test_public_tracking_exposes_status_but_not_personal_information(self):
        shipment = self.create_shipment()
        page = self.client.get(reverse("track"), {"tracking_id": shipment.tracking_id})
        self.assertContains(page, shipment.tracking_id)
        self.assertContains(page, "Live Shipment Location")
        response = self.client.get(
            reverse("shipment-api", args=[shipment.tracking_id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], ShipmentStatus.PENDING)
        self.assertEqual(response.json()["source_branch"], "Scranton")
        self.assertNotIn("sender_name", response.json())
        self.assertNotIn("receiver_name", response.json())
        self.assertNotIn("description", response.json())
        self.assertEqual(
            self.client.get(reverse("shipment-api", args=["PT20990000"])).status_code,
            404,
        )

    def test_tracking_ids_are_unique_and_edit_form_cannot_bypass_status_workflow(self):
        first = self.create_shipment()
        second_response = self.client.post(
            reverse("shipment-create"),
            self.shipment_data(receiver_name="Dwight Schrute"),
            follow=True,
        )
        self.assertEqual(second_response.status_code, 200)
        second = Shipment.objects.exclude(pk=first.pk).get()
        self.assertNotEqual(first.tracking_id, second.tracking_id)
        self.assertRegex(first.tracking_id, r"^PT\d{4,}$")

        edit_page = self.client.get(
            reverse("shipment-edit", args=[first.tracking_id])
        )
        self.assertNotContains(edit_page, 'name="status"')
        self.assertNotContains(edit_page, 'name="current_location"')
        self.assertEqual(first.history.count(), 1)

    def test_invalid_status_transition_is_rejected_without_history_mutation(self):
        shipment = self.create_shipment()
        response = self.post_status(shipment, ShipmentStatus.DELIVERED, "New York")
        self.assertRedirects(
            response, reverse("shipment-detail", args=[shipment.tracking_id])
        )
        shipment.refresh_from_db()
        self.assertEqual(shipment.status, ShipmentStatus.PENDING)
        self.assertEqual(shipment.history.count(), 1)

    def test_status_changes_are_broadcast_to_tracking_websocket_and_history_persists(self):
        shipment = self.create_shipment()

        async def verify_live_updates():
            communicator = WebsocketCommunicator(
                application,
                f"/ws/shipments/{shipment.tracking_id}/",
                headers=[(b"origin", b"http://127.0.0.1")],
            )
            connected, _ = await communicator.connect()
            self.assertTrue(connected)
            for status, location in [
                (ShipmentStatus.PICKED_UP, "Scranton dock"),
                (ShipmentStatus.IN_TRANSIT, "On the road"),
                (ShipmentStatus.OUT_FOR_DELIVERY, "New York hub"),
                (ShipmentStatus.DELIVERED, "New York branch"),
            ]:
                await sync_to_async(self.post_status, thread_sensitive=True)(
                    shipment, status, location
                )
                update = await communicator.receive_json_from(timeout=2)
                self.assertEqual(update["tracking_id"], shipment.tracking_id)
                self.assertEqual(update["status"], status)
                self.assertEqual(update["current_location"], location)
            await communicator.disconnect()

        async_to_sync(verify_live_updates)()
        shipment.refresh_from_db()
        self.assertEqual(shipment.status, ShipmentStatus.DELIVERED)
        self.assertEqual(shipment.history.count(), 5)
        self.assertEqual(
            list(shipment.history.values_list("new_status", flat=True)),
            [
                ShipmentStatus.PENDING,
                ShipmentStatus.PICKED_UP,
                ShipmentStatus.IN_TRANSIT,
                ShipmentStatus.OUT_FOR_DELIVERY,
                ShipmentStatus.DELIVERED,
            ],
        )
        self.assertEqual(
            ShipmentTrackingHistory.objects.filter(shipment=shipment).count(), 5
        )

    def test_admin_pages_require_staff_authentication(self):
        user_model = get_user_model()
        ordinary_user = user_model.objects.create_user(
            username="ordinary", password="safe-test-password"
        )
        self.client.force_login(ordinary_user)
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)
