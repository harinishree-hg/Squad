from django.contrib import admin

from .models import Branch, Shipment, ShipmentTrackingHistory


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "code")
    search_fields = ("name", "city", "code")


class ShipmentTrackingHistoryInline(admin.TabularInline):
    model = ShipmentTrackingHistory
    extra = 0
    can_delete = False
    readonly_fields = ("previous_status", "new_status", "location", "remarks", "updated_at")

    def has_add_permission(self, request, obj=None):
        return False



@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = (
        "tracking_id",
        "status",
        "source_branch",
        "destination_branch",
        "expected_delivery_date",
    )
    list_filter = ("status", "source_branch", "destination_branch")
    search_fields = ("tracking_id", "sender_name", "receiver_name")
    readonly_fields = (
        "tracking_id",
        "status",
        "driver",
        "current_location",
        "created_at",
        "updated_at",
    )
    inlines = [ShipmentTrackingHistoryInline]

    def has_delete_permission(self, request, obj=None):
        return False
