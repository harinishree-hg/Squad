from datetime import timedelta

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from papertrail.asgi import application
from .models import (
    Branch,
    Driver,
    DriverTrackingSession,
    Shipment,
    ShipmentGPSLocation,
    ShipmentStatus,
)


class DriverLocationWorkflowTests(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        user_model = get_user_model()
        self.admin = user_model.objects.create_user(
            username="fleetadmin",
            password="Admin-test-password!934",
            is_staff=True,
        )
        self.client.force_login(self.admin)
        self.source = Branch.objects.create(name="North", city="North City", code="NOR")
        self.destination = Branch.objects.create(
            name="South", city="South City", code="SOU"
        )
        self.shipment = self.make_shipment("GPS")
        self.other_shipment = self.make_shipment("OTHER")

    def make_shipment(self, description):
        today = timezone.localdate()
        return Shipment.objects.create(
            sender_name="Sender",
            receiver_name="Receiver",
            source_branch=self.source,
            destination_branch=self.destination,
            description=description,
            package_type="Carton",
            package_weight="2.00",
            shipment_date=today,
            expected_delivery_date=today + timedelta(days=2),
            status=ShipmentStatus.IN_TRANSIT,
        )

    def register_driver(self, *, username="driver.jordan", active=True):
        response = self.client.post(
            reverse("driver-create"),
            {
                "name": "Jordan Driver",
                "phone": "+1 555 010 2040",
                "email": "jordan@example.test",
                "username": username,
                "password": "Secure-test-driver!482",
                "is_active": "on" if active else "",
            },
        )
        self.assertRedirects(response, reverse("driver-list"))
        return Driver.objects.get(user__username=username)

    def assign(self, shipment, driver):
        return self.client.post(
            reverse("shipment-assign-driver", args=[shipment.tracking_id]),
            {"driver": driver.pk},
        )

    def test_staff_creates_hashed_driver_login_and_driver_sees_only_assigned_shipments(self):
        driver = self.register_driver()
        self.assertTrue(driver.user.check_password("Secure-test-driver!482"))
        self.assertFalse(driver.user.is_staff)
        self.assign(self.shipment, driver)

        self.client.logout()
        response = self.client.post(
            reverse("driver-login"),
            {"username": driver.user.username, "password": "Secure-test-driver!482"},
        )
        self.assertRedirects(response, reverse("driver-dashboard"))
        dashboard = self.client.get(reverse("driver-dashboard"))
        self.assertContains(dashboard, self.shipment.tracking_id)
        self.assertNotContains(dashboard, self.other_shipment.tracking_id)

    def test_inactive_driver_cannot_login_or_be_assigned(self):
        driver = self.register_driver(active=False)
        response = self.assign(self.shipment, driver)
        self.assertRedirects(
            response, reverse("shipment-detail", args=[self.shipment.tracking_id])
        )
        self.shipment.refresh_from_db()
        self.assertIsNone(self.shipment.driver)

        self.client.logout()
        response = self.client.post(
            reverse("driver-login"),
            {"username": driver.user.username, "password": "Secure-test-driver!482"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.wsgi_request.user.is_authenticated)

    def test_driver_creation_shows_validation_error_for_existing_username(self):
        response = self.client.post(
            reverse("driver-create"),
            {
                "name": "Duplicate Driver",
                "phone": "+1 555 010 2040",
                "email": "duplicate@example.test",
                "username": self.admin.username,
                "password": "Secure-test-driver!482",
                "is_active": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "That username is already in use.")
        self.assertEqual(Driver.objects.count(), 0)

    def test_staff_live_tracking_and_driver_edit_pages_render(self):
        driver = self.register_driver()
        self.assign(self.shipment, driver)

        live_page = self.client.get(reverse("live-tracking-dashboard"))
        self.assertContains(live_page, self.shipment.tracking_id)
        self.assertContains(live_page, driver.name)
        edit_page = self.client.get(reverse("driver-edit", args=[driver.pk]))
        self.assertContains(edit_page, driver.user.username)
        detail_page = self.client.get(
            reverse("shipment-detail", args=[self.shipment.tracking_id])
        )
        self.assertContains(detail_page, "Driver assignment")
        self.assertContains(detail_page, "GPS location history")

    def test_gps_is_saved_and_broadcast_only_to_the_assigned_shipment_then_stops(self):
        driver = self.register_driver()
        self.assign(self.shipment, driver)
        self.client.force_login(driver.user)

        async def verify_gps_flow():
            shipment_socket = WebsocketCommunicator(
                application,
                f"/ws/shipments/{self.shipment.tracking_id}/",
                headers=[(b"origin", b"http://127.0.0.1")],
            )
            unrelated_socket = WebsocketCommunicator(
                application,
                f"/ws/shipments/{self.other_shipment.tracking_id}/",
                headers=[(b"origin", b"http://127.0.0.1")],
            )
            self.assertTrue((await shipment_socket.connect())[0])
            self.assertTrue((await unrelated_socket.connect())[0])

            start = await sync_to_async(self.client.post, thread_sensitive=True)(
                reverse("driver-start-tracking", args=[self.shipment.pk])
            )
            self.assertEqual(start.status_code, 201)
            started_message = await shipment_socket.receive_json_from(timeout=2)
            self.assertEqual(started_message["event"], "tracking_state")
            self.assertTrue(started_message["tracking_active"])

            update = await sync_to_async(self.client.post, thread_sensitive=True)(
                reverse("driver-location-update", args=[self.shipment.pk]),
                {
                    "latitude": "12.345678",
                    "longitude": "76.543210",
                    "accuracy": "8.50",
                },
            )
            self.assertEqual(update.status_code, 201)
            gps_message = await shipment_socket.receive_json_from(timeout=2)
            self.assertEqual(gps_message["event"], "gps_location")
            self.assertEqual(
                gps_message["live_location"]["latitude"], "12.345678"
            )
            self.assertTrue(
                await unrelated_socket.receive_nothing(timeout=0.1)
            )

            stop = await sync_to_async(self.client.post, thread_sensitive=True)(
                reverse("driver-stop-tracking", args=[self.shipment.pk])
            )
            self.assertEqual(stop.status_code, 200)
            stopped_message = await shipment_socket.receive_json_from(timeout=2)
            self.assertFalse(stopped_message["tracking_active"])
            rejected_update = await sync_to_async(
                self.client.post, thread_sensitive=True
            )(
                reverse("driver-location-update", args=[self.shipment.pk]),
                {
                    "latitude": "12.345679",
                    "longitude": "76.543211",
                    "accuracy": "8.50",
                },
            )
            self.assertEqual(rejected_update.status_code, 409)
            await shipment_socket.disconnect()
            await unrelated_socket.disconnect()

        async_to_sync(verify_gps_flow)()
        self.assertEqual(ShipmentGPSLocation.objects.filter(shipment=self.shipment).count(), 1)
        session = DriverTrackingSession.objects.get(shipment=self.shipment)
        self.assertIsNotNone(session.stopped_at)

    def test_invalid_coordinates_and_unassigned_location_posts_are_rejected(self):
        driver = self.register_driver()
        self.assign(self.shipment, driver)
        self.client.force_login(driver.user)

        response = self.client.post(
            reverse("driver-start-tracking", args=[self.shipment.pk])
        )
        self.assertEqual(response.status_code, 201)
        response = self.client.post(
            reverse("driver-location-update", args=[self.shipment.pk]),
            {"latitude": "91", "longitude": "181", "accuracy": "-1"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ShipmentGPSLocation.objects.count(), 0)

        response = self.client.post(
            reverse("driver-location-update", args=[self.other_shipment.pk]),
            {"latitude": "12", "longitude": "76", "accuracy": "5"},
        )
        self.assertEqual(response.status_code, 404)

    def test_reassignment_stops_old_session_and_hides_former_driver_location(self):
        old_driver = self.register_driver()
        new_driver = self.register_driver(username="driver.river")
        self.assign(self.shipment, old_driver)
        self.client.force_login(old_driver.user)
        self.client.post(
            reverse("driver-start-tracking", args=[self.shipment.pk])
        )
        self.client.post(
            reverse("driver-location-update", args=[self.shipment.pk]),
            {"latitude": "12.345678", "longitude": "76.543210", "accuracy": "8.50"},
        )

        self.client.force_login(self.admin)
        self.assign(self.shipment, new_driver)
        session = DriverTrackingSession.objects.get(shipment=self.shipment)
        self.assertIsNotNone(session.stopped_at)
        public_location = self.client.get(
            reverse("shipment-api", args=[self.shipment.tracking_id])
        ).json()
        self.assertFalse(public_location["tracking_active"])
        self.assertIsNone(public_location["live_location"])

        self.client.force_login(old_driver.user)
        response = self.client.post(
            reverse("driver-location-update", args=[self.shipment.pk]),
            {"latitude": "12.345679", "longitude": "76.543211", "accuracy": "8.50"},
        )
        self.assertEqual(response.status_code, 404)

    def test_delivery_status_automatically_stops_driver_tracking(self):
        driver = self.register_driver()
        self.assign(self.shipment, driver)
        self.client.force_login(driver.user)
        start = self.client.post(
            reverse("driver-start-tracking", args=[self.shipment.pk])
        )
        self.assertEqual(start.status_code, 201)

        self.client.force_login(self.admin)
        self.client.post(
            reverse("shipment-status", args=[self.shipment.tracking_id]),
            {
                "status": ShipmentStatus.OUT_FOR_DELIVERY,
                "current_location": "Destination hub",
                "remarks": "Out for final delivery",
            },
        )
        self.client.post(
            reverse("shipment-status", args=[self.shipment.tracking_id]),
            {
                "status": ShipmentStatus.DELIVERED,
                "current_location": "Destination",
                "remarks": "Delivered",
            },
        )
        session = DriverTrackingSession.objects.get(shipment=self.shipment)
        self.assertIsNotNone(session.stopped_at)
        self.shipment.refresh_from_db()
        self.assertEqual(self.shipment.status, ShipmentStatus.DELIVERED)

    def test_deactivating_a_driver_stops_their_tracking_session(self):
        driver = self.register_driver()
        self.assign(self.shipment, driver)
        self.client.force_login(driver.user)
        start = self.client.post(
            reverse("driver-start-tracking", args=[self.shipment.pk])
        )
        self.assertEqual(start.status_code, 201)

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("driver-edit", args=[driver.pk]),
            {
                "name": driver.name,
                "phone": driver.phone,
                "email": driver.email,
                "username": driver.user.username,
                "password": "",
                "is_active": "",
            },
        )
        self.assertRedirects(response, reverse("driver-list"))
        driver.refresh_from_db()
        driver.user.refresh_from_db()
        self.assertFalse(driver.is_active)
        self.assertFalse(driver.user.is_active)
        self.assertIsNotNone(
            DriverTrackingSession.objects.get(shipment=self.shipment).stopped_at
        )

    def test_driver_logout_stops_live_tracking(self):
        driver = self.register_driver()
        self.assign(self.shipment, driver)
        self.client.force_login(driver.user)
        start = self.client.post(
            reverse("driver-start-tracking", args=[self.shipment.pk])
        )
        self.assertEqual(start.status_code, 201)

        response = self.client.post(reverse("driver-logout"))

        self.assertRedirects(response, reverse("driver-login"))
        session = DriverTrackingSession.objects.get(shipment=self.shipment)
        self.assertIsNotNone(session.stopped_at)

    def test_location_api_requires_authentication_and_csrf(self):
        self.register_driver()
        self.assign(self.shipment, Driver.objects.get(user__username="driver.jordan"))
        self.client.logout()
        response = self.client.post(
            reverse("driver-location-update", args=[self.shipment.pk]),
            {"latitude": "12", "longitude": "76", "accuracy": "5"},
        )
        self.assertEqual(response.status_code, 401)

        csrf_client = self.client_class(enforce_csrf_checks=True)
        response = csrf_client.post(
            reverse("driver-location-update", args=[self.shipment.pk]),
            {"latitude": "12", "longitude": "76", "accuracy": "5"},
        )
        self.assertEqual(response.status_code, 403)

        csrf_client.force_login(Driver.objects.get(user__username="driver.jordan").user)
        response = csrf_client.post(
            reverse("driver-start-tracking", args=[self.shipment.pk])
        )
        self.assertEqual(response.status_code, 403)
