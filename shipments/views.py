from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib import messages
from django.contrib.auth import authenticate, login
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .forms import (
    BranchForm,
    DriverAssignmentForm,
    LoginForm,
    ShipmentForm,
    ShipmentStatusForm,
)
from .models import Branch, Shipment, ShipmentStatus, ShipmentTrackingHistory
from .gps import shipment_live_state
from .notifications import broadcast_tracking_state
from .services import set_shipment_status, stop_active_tracking


def tracking_payload(shipment):
    payload = {
        "tracking_id": shipment.tracking_id,
        "status": shipment.status,
        "source_branch": shipment.source_branch.name,
        "destination_branch": shipment.destination_branch.name,
        "expected_delivery_date": shipment.expected_delivery_date.isoformat(),
        "current_location": shipment.current_location,
        "updated_at": timezone.localtime(shipment.updated_at).isoformat(),
        "history": [
            {
                "previous_status": item.previous_status,
                "new_status": item.new_status,
                "location": item.location,
                "remarks": item.remarks,
                "updated_at": timezone.localtime(item.updated_at).isoformat(),
            }
            for item in shipment.history.all()
        ],
    }
    payload.update(shipment_live_state(shipment))
    return payload


def tracking_page(request):
    tracking_id = request.GET.get("tracking_id", "").strip().upper()
    shipment = None
    error = ""
    if tracking_id:
        shipment = (
            Shipment.objects.select_related("source_branch", "destination_branch")
            .filter(tracking_id__iexact=tracking_id)
            .first()
        )
        if shipment is None:
            error = "We couldn't find that tracking ID. Check it and try again."
        else:
            shipment.public_tracking = tracking_payload(shipment)
    return render(
        request,
        "shipments/tracking.html",
        {"shipment": shipment, "tracking_id": tracking_id, "error": error},
    )


@require_GET
def shipment_api(request, tracking_id):
    shipment = get_object_or_404(
        Shipment.objects.select_related("source_branch", "destination_branch"),
        tracking_id__iexact=tracking_id.strip(),
    )
    return JsonResponse(tracking_payload(shipment))


def login_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = LoginForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = authenticate(
            request,
            username=form.cleaned_data["username"],
            password=form.cleaned_data["password"],
        )
        if user is not None and user.is_staff:
            login(request, user)
            next_url = request.GET.get("next", "")
            if url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect("dashboard")
        messages.error(request, "Invalid username or password.")
    return render(request, "shipments/login.html", {"form": form})


@staff_member_required
def dashboard(request):
    status_counts = dict(
        Shipment.objects.values_list("status")
        .annotate(count=Count("id"))
        .values_list("status", "count")
    )
    stats = {
        "total": Shipment.objects.count(),
        "pending": status_counts.get(ShipmentStatus.PENDING, 0),
        "picked_up": status_counts.get(ShipmentStatus.PICKED_UP, 0),
        "in_transit": status_counts.get(ShipmentStatus.IN_TRANSIT, 0),
        "out_for_delivery": status_counts.get(ShipmentStatus.OUT_FOR_DELIVERY, 0),
        "delivered": status_counts.get(ShipmentStatus.DELIVERED, 0),
        "delayed": status_counts.get(ShipmentStatus.DELAYED, 0),
    }
    recent_shipments = Shipment.objects.select_related(
        "source_branch", "destination_branch"
    )[:8]
    return render(
        request,
        "shipments/dashboard.html",
        {"stats": stats, "recent_shipments": recent_shipments},
    )


@staff_member_required
def shipment_list(request):
    shipments = Shipment.objects.select_related("source_branch", "destination_branch")
    status = request.GET.get("status", "").strip()
    query = request.GET.get("q", "").strip()
    if status in ShipmentStatus.values:
        shipments = shipments.filter(status=status)
    if query:
        shipments = shipments.filter(
            Q(tracking_id__icontains=query)
            | Q(receiver_name__icontains=query)
            | Q(sender_name__icontains=query)
        )
    return render(
        request,
        "shipments/shipment_list.html",
        {
            "shipments": shipments,
            "statuses": ShipmentStatus.choices,
            "selected_status": status,
            "query": query,
        },
    )


@staff_member_required
@require_http_methods(["GET", "POST"])
def shipment_create(request):
    form = ShipmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            shipment = form.save(commit=False)
            shipment.save()
            ShipmentTrackingHistory.objects.create(
                shipment=shipment,
                previous_status="",
                new_status=shipment.status,
                location=shipment.current_location,
                remarks=form.cleaned_data["remarks"].strip(),
            )
        messages.success(request, f"Shipment {shipment.tracking_id} was created.")
        return redirect("shipment-detail", tracking_id=shipment.tracking_id)
    return render(
        request,
        "shipments/shipment_form.html",
        {"form": form, "is_create": True, "branch_count": Branch.objects.count()},
    )


@staff_member_required
def shipment_detail(request, tracking_id):
    shipment = get_object_or_404(
        Shipment.objects.select_related("source_branch", "destination_branch")
        .select_related("driver", "driver__user")
        .prefetch_related("history", "gps_locations", "driver_tracking_sessions"),
        tracking_id=tracking_id,
    )
    gps_history_page = Paginator(
        shipment.gps_locations.select_related("driver"), 50
    ).get_page(request.GET.get("gps_page"))
    return render(
        request,
        "shipments/shipment_detail.html",
        {
            "shipment": shipment,
            "shipment_statuses": ShipmentStatus.choices,
            "gps_history_page": gps_history_page,
            "assignment_form": DriverAssignmentForm(shipment=shipment),
        },
    )


@staff_member_required
@require_http_methods(["GET", "POST"])
def shipment_edit(request, tracking_id):
    shipment = get_object_or_404(Shipment, tracking_id=tracking_id)
    form = ShipmentForm(request.POST or None, instance=shipment)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            shipment = form.save()
        messages.success(request, f"Shipment {shipment.tracking_id} was updated.")
        return redirect("shipment-detail", tracking_id=shipment.tracking_id)
    return render(
        request,
        "shipments/shipment_form.html",
        {"form": form, "shipment": shipment, "is_create": False, "branch_count": 0},
    )


def _broadcast_shipment(shipment):
    async_to_sync(get_channel_layer().group_send)(
        f"shipment_{shipment.tracking_id.lower()}",
        {
            "type": "shipment.update",
            "payload": {
                **tracking_payload(shipment),
                "event": "shipment_update",
            },
        },
    )


@staff_member_required
@require_POST
def shipment_status_update(request, tracking_id):
    shipment = get_object_or_404(
        Shipment.objects.select_related("source_branch", "destination_branch"),
        tracking_id=tracking_id,
    )
    form = ShipmentStatusForm(request.POST)
    if form.is_valid():
        try:
            with transaction.atomic():
                shipment = Shipment.objects.select_related(
                    "source_branch", "destination_branch"
                ).get(pk=shipment.pk)
                previous_status = shipment.status
                previous_location = shipment.current_location
                set_shipment_status(
                    shipment,
                    status=form.cleaned_data["status"],
                    location=form.cleaned_data["current_location"],
                    remarks=form.cleaned_data["remarks"],
                )
                changed = (
                    shipment.status != previous_status
                    or shipment.current_location != previous_location
                    or bool(form.cleaned_data["remarks"].strip())
                )
                if changed:
                    if shipment.status == ShipmentStatus.DELIVERED:
                        if stop_active_tracking(shipment=shipment):
                            transaction.on_commit(
                                lambda: broadcast_tracking_state(shipment, active=False)
                            )
                    transaction.on_commit(lambda: _broadcast_shipment(shipment))
        except ValidationError as error:
            messages.error(request, " ".join(error.messages))
        else:
            messages.success(request, f"Shipment {shipment.tracking_id} was updated.")
            return redirect("shipment-detail", tracking_id=shipment.tracking_id)
    else:
        messages.error(request, "Please provide a valid status update.")
    return redirect("shipment-detail", tracking_id=tracking_id)


@staff_member_required
@require_http_methods(["GET", "POST"])
def branch_list(request):
    form = BranchForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        branch = form.save()
        messages.success(request, f"{branch.name} branch was added.")
        return redirect("branch-list")
    return render(
        request,
        "shipments/branch_list.html",
        {"form": form, "branches": Branch.objects.all()},
    )
