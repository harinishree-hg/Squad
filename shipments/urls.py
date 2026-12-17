from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .inventory_views import inventory, stock_alerts

urlpatterns = [
    path("dashboard/stock-alerts/", stock_alerts, name="stock-alerts"),
    path("dashboard/inventory/", inventory, name="inventory"),
    path("", views.tracking_page, name="track"),
    path("api/shipments/<str:tracking_id>/", views.shipment_api, name="shipment-api"),
    path("login/", views.login_view, name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("dashboard/shipments/", views.shipment_list, name="shipment-list"),
    path("dashboard/shipments/new/", views.shipment_create, name="shipment-create"),
    path(
        "dashboard/shipments/<str:tracking_id>/",
        views.shipment_detail,
        name="shipment-detail",
    ),
    path(
        "dashboard/shipments/<str:tracking_id>/edit/",
        views.shipment_edit,
        name="shipment-edit",
    ),
    path(
        "dashboard/shipments/<str:tracking_id>/status/",
        views.shipment_status_update,
        name="shipment-status",
    ),
    path("dashboard/branches/", views.branch_list, name="branch-list"),
]
