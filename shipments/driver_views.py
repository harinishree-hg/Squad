from functools import wraps

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import DriverAccountForm, DriverAssignmentForm, GPSLocationForm, LoginForm
from .gps import gps_location_payload, shipment_live_state
from .models import (
    Driver,
    DriverTrackingSession,
    Shipment,
    ShipmentGPSLocation,
    ShipmentStatus,
)
from .notifications import (
    broadcast_gps_location,
    broadcast_tracking_state,
)
from .services import stop_active_tracking


def _driver_required(view):
    @wraps(view)
    def checked_view(request, *args, **kwargs):
        try:
            driver = request.user.driver_profile
        except (AttributeError, Driver.DoesNotExist):
            messages.error(request, "Sign in with an active driver account.")
            return redirect("driver-login")
        if not request.user.is_active or not driver.is_active:
            logout(request)
            messages.error(request, "This driver account is inactive.")
            return redirect("driver-login")
        request.driver_profile = driver
        return view(request, *args, **kwargs)

    return login_required(login_url="driver-login")(checked_view)


def _driver_api_required(view):
    @wraps(view)
    def checked_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse({"error": "Driver sign-in is required."}, status=401)
        try:
            driver = request.user.driver_profile
        except (AttributeError, Driver.DoesNotExist):
            return JsonResponse({"error": "This account is not a registered driver."}, status=403)
        if not request.user.is_active or not driver.is_active:
            return JsonResponse({"error": "This driver account is inactive."}, status=403)
        request.driver_profile = driver
        return view(request, *args, **kwargs)

    return checked_view


def _assigned_shipment(driver, shipment_id):
    return (
        Shipment.objects.select_related("driver")
        .filter(pk=shipment_id, driver=driver)
        .first()
    )


def driver_login(request):
    if request.user.is_authenticated:
        try:
            driver = request.user.driver_profile
        except (AttributeError, Driver.DoesNotExist):
            return redirect("dashboard" if request.user.is_staff else "login")
        if driver.is_active and request.user.is_active:
            return redirect("driver-dashboard")

    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = authenticate(
            request,
            username=form.cleaned_data["username"],
            password=form.cleaned_data["password"],
        )
        if user is not None and user.is_active:
            try:
                driver = user.driver_profile
            except Driver.DoesNotExist:
                driver = None
            if driver is not None and driver.is_active:
                login(request, user)
                return redirect("driver-dashboard")
        messages.error(request, "Invalid driver username or password.")
    return render(request, "shipments/driver_login.html", {"form": form})


@require_POST
@require_POST
def driver_logout(request):
    if request.user.is_authenticated:
        try:
            driver = request.user.driver_profile
        except (AttributeError, Driver.DoesNotExist):
            driver = None
        if driver is not None:
            with transaction.atomic():
                shipments = list(
                    Shipment.objects.filter(
                        driver_tracking_sessions__driver=driver,
                        driver_tracking_sessions__stopped_at__isnull=True,
                    ).distinct()
                )
                if stop_active_tracking(driver=driver):
                    for shipment in shipments:
                        transaction.on_commit(
                            lambda shipment=shipment: broadcast_tracking_state(
                                shipment, active=False
                            )
                        )
    logout(request)
    return redirect("driver-login")


@staff_member_required
def driver_list(request):
    drivers = Driver.objects.select_related("user").prefetch_related(
        "assigned_shipments"
    )
    return render(request, "shipments/driver_list.html", {"drivers": drivers})


@staff_member_required
def driver_create(request):
    form = DriverAccountForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            user = get_user_model().objects.create_user(
                username=form.cleaned_data["username"],
                email=form.cleaned_data["email"],
                password=form.cleaned_data["password"],
            )
            user.is_active = form.cleaned_data["is_active"]
            user.save(update_fields=["is_active"])
            driver = Driver.objects.create(
                user=user,
                name=form.cleaned_data["name"],
                phone=form.cleaned_data["phone"],
                email=form.cleaned_data["email"],
                is_active=form.cleaned_data["is_active"],
            )
        messages.success(request, f"Driver account for {driver.name} was created.")
        return redirect("driver-list")
    return render(
        request,
        "shipments/driver_form.html",
        {"form": form, "is_create": True},
    )


@staff_member_required
def driver_edit(request, driver_id):
    driver = get_object_or_404(Driver.objects.select_related("user"), pk=driver_id)
    form = DriverAccountForm(request.POST or None, driver=driver)
    if request.method == "POST" and form.is_valid():
        was_active = driver.is_active
        with transaction.atomic():
            user = driver.user
            user.username = form.cleaned_data["username"]
            user.email = form.cleaned_data["email"]
            user.is_active = form.cleaned_data["is_active"]
            if form.cleaned_data["password"]:
                user.set_password(form.cleaned_data["password"])
            user.save()
            driver.name = form.cleaned_data["name"]
            driver.phone = form.cleaned_data["phone"]
            driver.email = form.cleaned_data["email"]
            driver.is_active = form.cleaned_data["is_active"]
            driver.save()
            if was_active and not driver.is_active:
                shipments = list(
                    Shipment.objects.filter(
                        driver_tracking_sessions__driver=driver,
                        driver_tracking_sessions__stopped_at__isnull=True,
                    ).distinct()
                )
                stop_active_tracking(driver=driver)
                for shipment in shipments:
                    transaction.on_commit(
                        lambda shipment=shipment: broadcast_tracking_state(
                            shipment, active=False
                        )
                    )
        messages.success(request, f"Driver account for {driver.name} was updated.")
        return redirect("driver-list")
    return render(
        request,
        "shipments/driver_form.html",
        {"form": form, "driver": driver, "is_create": False},
    )


@staff_member_required
@require_POST
def shipment_assign_driver(request, tracking_id):
    shipment = get_object_or_404(
        Shipment.objects.select_related("driver"), tracking_id=tracking_id
    )
    form = DriverAssignmentForm(request.POST, shipment=shipment)
    if not form.is_valid():
        messages.error(request, "Choose an active driver or Unassigned.")
        return redirect("shipment-detail", tracking_id=tracking_id)

    driver = form.cleaned_data["driver"]
    if shipment.driver_id == (driver.pk if driver else None):
        messages.info(request, "The shipment's driver assignment is unchanged.")
        return redirect("shipment-detail", tracking_id=tracking_id)

    with transaction.atomic():
        stop_active_tracking(shipment=shipment)
        shipment.driver = driver
        shipment.save(update_fields=["driver", "updated_at"])
        transaction.on_commit(
            lambda: broadcast_tracking_state(shipment, active=False)
        )
    messages.success(
        request,
        f"Driver assignment updated for {shipment.tracking_id}.",
    )
    return redirect("shipment-detail", tracking_id=tracking_id)


@_driver_required
def driver_dashboard(request):
    shipments = list(
        Shipment.objects.filter(driver=request.driver_profile)
        .select_related("source_branch", "destination_branch")
        .order_by("expected_delivery_date")
    )
    for shipment in shipments:
        shipment.active_tracking_session = shipment.driver_tracking_sessions.filter(
            driver=request.driver_profile, stopped_at__isnull=True
        ).first()
        shipment.location_tracking_active = shipment_live_state(shipment)[
            "tracking_active"
        ]
        shipment.latest_driver_location = shipment.gps_locations.filter(
            driver=request.driver_profile
        ).first()
    return render(
        request,
        "shipments/driver_dashboard.html",
        {"shipments": shipments, "driver": request.driver_profile},
    )


@_driver_api_required
@require_POST
def driver_start_tracking(request, shipment_id):
    shipment = _assigned_shipment(request.driver_profile, shipment_id)
    if shipment is None:
        return JsonResponse(
            {"error": "This shipment is not assigned to your driver account."},
            status=404,
        )
    if shipment.status == ShipmentStatus.DELIVERED:
        return JsonResponse(
            {"error": "Live tracking is unavailable for a delivered shipment."},
            status=409,
        )

    try:
        with transaction.atomic():
            session, created = DriverTrackingSession.objects.get_or_create(
                shipment=shipment,
                stopped_at=None,
                defaults={"driver": request.driver_profile},
            )
            if session.driver_id != request.driver_profile.pk:
                return JsonResponse(
                    {"error": "This shipment has an active session for another driver."},
                    status=409,
                )
            if created:
                transaction.on_commit(
                    lambda: broadcast_tracking_state(shipment, active=True)
                )
    except IntegrityError:
        return JsonResponse(
            {"error": "A tracking session is already active. Refresh and try again."},
            status=409,
        )
    return JsonResponse(
        {"tracking_active": True, "already_active": not created},
        status=200 if not created else 201,
    )


@_driver_api_required
@require_POST
def driver_location_update(request, shipment_id):
    shipment = _assigned_shipment(request.driver_profile, shipment_id)
    if shipment is None:
        return JsonResponse(
            {"error": "This shipment is not assigned to your driver account."},
            status=404,
        )
    if shipment.status == ShipmentStatus.DELIVERED:
        return JsonResponse(
            {"error": "Location sharing is closed for a delivered shipment."},
            status=409,
        )
    form = GPSLocationForm(request.POST)
    if not form.is_valid():
        return JsonResponse(
            {"error": "Invalid GPS coordinates or accuracy.", "fields": form.errors},
            status=400,
        )

    try:
        with transaction.atomic():
            session = DriverTrackingSession.objects.filter(
                shipment=shipment,
                driver=request.driver_profile,
                stopped_at__isnull=True,
            ).first()
            if session is None:
                return JsonResponse(
                    {"error": "Start live tracking before sending GPS updates."},
                    status=409,
                )
            location = ShipmentGPSLocation(
                shipment=shipment,
                driver=request.driver_profile,
                latitude=form.cleaned_data["latitude"],
                longitude=form.cleaned_data["longitude"],
                accuracy=form.cleaned_data["accuracy"],
            )
            location.full_clean()
            location.save()
            location_data = gps_location_payload(location)
            transaction.on_commit(
                lambda: broadcast_gps_location(
                    shipment,
                    {
                        "event": "gps_location",
                        "tracking_id": shipment.tracking_id,
                        "tracking_active": True,
                        "live_location": location_data,
                    },
                )
            )
    except ValidationError as error:
        return JsonResponse(
            {"error": "The GPS update did not pass validation.", "details": error.messages},
            status=400,
        )
    return JsonResponse(
        {
            "tracking_id": shipment.tracking_id,
            "live_location": location_data,
            "tracking_active": True,
        },
        status=201,
    )


@_driver_api_required
@require_POST
def driver_stop_tracking(request, shipment_id):
    shipment = _assigned_shipment(request.driver_profile, shipment_id)
    if shipment is None:
        return JsonResponse(
            {"error": "This shipment is not assigned to your driver account."},
            status=404,
        )
    with transaction.atomic():
        session = DriverTrackingSession.objects.filter(
            shipment=shipment,
            driver=request.driver_profile,
            stopped_at__isnull=True,
        ).first()
        if session is not None:
            session.stopped_at = timezone.now()
            session.save(update_fields=["stopped_at"])
            transaction.on_commit(
                lambda: broadcast_tracking_state(shipment, active=False)
            )
    return JsonResponse({"tracking_active": False})


@staff_member_required
def live_tracking_dashboard(request):
    shipments = (
        Shipment.objects.filter(driver__isnull=False)
        .select_related("driver", "driver__user", "source_branch", "destination_branch")
        .order_by("driver__name", "tracking_id")
    )
    entries = []
    for shipment in shipments:
        live_state = shipment_live_state(shipment)
        entries.append(
            {
                "tracking_id": shipment.tracking_id,
                "shipment_id": shipment.pk,
                "driver_name": shipment.driver.name,
                "driver_active": shipment.driver.is_active
                and shipment.driver.user.is_active,
                "source": shipment.source_branch.city,
                "destination": shipment.destination_branch.city,
                "status": shipment.status,
                "tracking_active": live_state["tracking_active"],
                "live_location": live_state["live_location"],
                "ws_path": f"/ws/shipments/{shipment.tracking_id}/",
                "api_path": f"/api/shipments/{shipment.tracking_id}/",
            }
        )
    return render(
        request,
        "shipments/live_tracking.html",
        {"entries": entries},
    )
