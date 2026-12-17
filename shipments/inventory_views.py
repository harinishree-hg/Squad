from django.contrib import messages
from django.http import JsonResponse
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import redirect, render
from django.utils import timezone

from .inventory import predict
from .models import Branch, Shipment, ShipmentStatus
from .stock_models import StockReading


@staff_member_required
def stock_alerts(request):
    groups = {}
    for r in StockReading.objects.select_related("branch"):
        groups.setdefault((r.branch.name, r.item), []).append((r.date, r.quantity))
    alerts = []
    for (branch, item), readings in groups.items():
        p = predict(readings)
        if p["level"] in ("Critical", "Low"):
            alerts.append(f"{p['level']}: {item} at {branch}, {p['stock']} left")
    return JsonResponse({"alerts": alerts})


@staff_member_required
def inventory(request):
    if request.method == "POST":
        branch = Branch.objects.filter(pk=request.POST.get("branch") or 0).first()
        item = request.POST.get("item", "").strip().title()
        qty = request.POST.get("quantity", "")
        if branch and item and qty.isdecimal():
            qty, kind, today = int(qty), request.POST.get("kind"), timezone.localdate()
            last = StockReading.objects.filter(branch=branch, item=item[:60]).order_by("date").last()
            stock = last.quantity if last else 0
            if kind == "used" and qty > stock:
                messages.error(request, f"Only {stock} in stock.")
                return redirect("inventory")
            new = stock - qty if kind == "used" else stock + qty if kind == "received" else qty
            row, _ = StockReading.objects.get_or_create(
                branch=branch, item=item[:60], date=today, defaults={"quantity": new})
            row.quantity = new
            if kind == "used":
                row.used_today += qty
            row.save()
            messages.success(request, f"Saved. Current stock: {new}.")
        else:
            messages.error(request, "Choose a branch, an item and a whole number.")
        return redirect("inventory")

    groups = {}
    for r in StockReading.objects.select_related("branch"):
        groups.setdefault((r.branch, r.item), []).append((r.date, r.quantity))
    rows = [{"branch": b, "item": i, **predict(v)} for (b, i), v in groups.items()]
    today_use = {(r.branch_id, r.item): r.used_today
                 for r in StockReading.objects.filter(date=timezone.localdate())}
    for row in rows:
        row["today"] = today_use.get((row["branch"].pk, row["item"]), 0)
    for row in rows:
        # Checkpoint 1 link: is something already on its way to this branch?
        row["incoming"] = (Shipment.objects.filter(destination_branch=row["branch"])
                           .exclude(status=ShipmentStatus.DELIVERED)
                           .order_by("expected_delivery_date").first())
        # Agent: can another branch spare this item?
        spare = [o for o in rows if o["item"] == row["item"] and o["branch"] != row["branch"]
                 and o["rate"] and o["stock"] - o["rate"] * 14 >= row["order"]]
        if not row["order"]:
            row["action"] = "No action"
        elif row["incoming"]:
            row["action"] = "Check the incoming shipment covers it"
        elif spare:
            row["action"] = f"Transfer {row['order']} from {spare[0]['branch'].name}"
        else:
            row["action"] = f"Order {row['order']}"
    rows.sort(key=lambda r: (r["left"] is None, r["left"] or 0))
    return render(request, "shipments/inventory.html", {"rows": rows, "branches": Branch.objects.all()})
