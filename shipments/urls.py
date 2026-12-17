from django.contrib.auth import views as auth_views
from django.urls import path

from . import driver_views, views

urlpatterns = [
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
    path("dashboard/drivers/", driver_views.driver_list, name="driver-list"),
    path("dashboard/drivers/new/", driver_views.driver_create, name="driver-create"),
    path(
        "dashboard/drivers/<int:driver_id>/edit/",
        driver_views.driver_edit,
        name="driver-edit",
    ),
    path(
        "dashboard/live-tracking/",
        driver_views.live_tracking_dashboard,
        name="live-tracking-dashboard",
    ),
    path(
        "dashboard/shipments/<str:tracking_id>/assign-driver/",
        driver_views.shipment_assign_driver,
        name="shipment-assign-driver",
    ),
    path("driver/login/", driver_views.driver_login, name="driver-login"),
    path("driver/logout/", driver_views.driver_logout, name="driver-logout"),
    path("driver/", driver_views.driver_dashboard, name="driver-dashboard"),
    path(
        "api/driver/shipments/<int:shipment_id>/start/",
        driver_views.driver_start_tracking,
        name="driver-start-tracking",
    ),
    path(
        "api/driver/shipments/<int:shipment_id>/location/",
        driver_views.driver_location_update,
        name="driver-location-update",
    ),
    path(
        "api/driver/shipments/<int:shipment_id>/stop/",
        driver_views.driver_stop_tracking,
        name="driver-stop-tracking",
    ),
]
