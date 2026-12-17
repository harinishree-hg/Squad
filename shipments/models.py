from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models, transaction
from django.utils import timezone


class ShipmentStatus(models.TextChoices):
    PENDING = "Pending", "Pending"
    PICKED_UP = "Picked Up", "Picked Up"
    IN_TRANSIT = "In Transit", "In Transit"
    OUT_FOR_DELIVERY = "Out for Delivery", "Out for Delivery"
    DELIVERED = "Delivered", "Delivered"
    DELAYED = "Delayed", "Delayed"


class Branch(models.Model):
    name = models.CharField(max_length=100, unique=True)
    city = models.CharField(max_length=100)
    code = models.CharField(max_length=12, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} · {self.city}"


class Driver(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="driver_profile",
    )
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=32)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "pk"]

    def __str__(self):
        return self.name


class Shipment(models.Model):
    tracking_id = models.CharField(max_length=20, unique=True, blank=True)
    sender_name = models.CharField(max_length=120)
    receiver_name = models.CharField(max_length=120)
    source_branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="outgoing_shipments"
    )
    destination_branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, related_name="incoming_shipments"
    )
    driver = models.ForeignKey(
        Driver,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assigned_shipments",
    )
    description = models.CharField(max_length=240)
    package_type = models.CharField(max_length=60)
    package_weight = models.DecimalField(
        max_digits=8, decimal_places=2, validators=[MinValueValidator(0.01)]
    )
    shipment_date = models.DateField()
    expected_delivery_date = models.DateField()
    status = models.CharField(
        max_length=24, choices=ShipmentStatus.choices, default=ShipmentStatus.PENDING
    )
    current_location = models.CharField(max_length=120, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(source_branch=models.F("destination_branch")),
                name="different_shipment_branches",
            ),
            models.CheckConstraint(
                condition=models.Q(expected_delivery_date__gte=models.F("shipment_date")),
                name="delivery_not_before_shipment",
            ),
        ]

    def save(self, *args, **kwargs):
        is_new = self._state.adding
        if is_new and not self.tracking_id:
            with transaction.atomic():
                super().save(*args, **kwargs)
                self.tracking_id = f"PT{timezone.localdate().year}{self.pk:04d}"
                super().save(update_fields=["tracking_id"])
            return
        super().save(*args, **kwargs)

    def __str__(self):
        return self.tracking_id or f"Shipment {self.pk}"


class DriverTrackingSession(models.Model):
    shipment = models.ForeignKey(
        Shipment, on_delete=models.CASCADE, related_name="driver_tracking_sessions"
    )
    driver = models.ForeignKey(
        Driver, on_delete=models.PROTECT, related_name="tracking_sessions"
    )
    started_at = models.DateTimeField(default=timezone.now)
    stopped_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-started_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["shipment"],
                condition=models.Q(stopped_at__isnull=True),
                name="one_active_tracking_session_per_shipment",
            )
        ]

    @property
    def is_active(self):
        return self.stopped_at is None

    def __str__(self):
        state = "active" if self.is_active else "stopped"
        return f"{self.shipment.tracking_id} · {self.driver.name} · {state}"


class ShipmentGPSLocation(models.Model):
    shipment = models.ForeignKey(
        Shipment, on_delete=models.CASCADE, related_name="gps_locations"
    )
    driver = models.ForeignKey(
        Driver, on_delete=models.PROTECT, related_name="gps_locations"
    )
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    accuracy = models.DecimalField(
        max_digits=9, decimal_places=2, validators=[MinValueValidator(0)]
    )
    recorded_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-recorded_at", "-pk"]
        indexes = [
            models.Index(
                fields=["shipment", "-recorded_at"], name="shipment_gps_latest_idx"
            )
        ]

    def __str__(self):
        return f"{self.shipment.tracking_id} GPS · {self.recorded_at:%Y-%m-%d %H:%M}"


class ShipmentTrackingHistory(models.Model):
    shipment = models.ForeignKey(
        Shipment, on_delete=models.CASCADE, related_name="history"
    )
    previous_status = models.CharField(
        max_length=24, choices=ShipmentStatus.choices, blank=True
    )
    new_status = models.CharField(max_length=24, choices=ShipmentStatus.choices)
    location = models.CharField(max_length=120, blank=True)
    remarks = models.TextField(blank=True)
    updated_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["updated_at", "pk"]
        verbose_name_plural = "shipment tracking histories"

    def __str__(self):
        return f"{self.shipment.tracking_id}: {self.new_status}"
