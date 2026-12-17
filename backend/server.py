from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = BASE_DIR / "data" / "shipments.json"
FRONTEND_FILE = BASE_DIR / "frontend" / "index.html"
INVENTORY_FILE = BASE_DIR / "data" / "inventory.json"

ALLOWED_STATUSES = {"Created", "Packed", "In Transit", "Delayed", "Delivered"}

KNOWN_PLACES = {
    "scranton warehouse": [41.4089, -75.6624],
    "scranton": [41.4089, -75.6624],
    "nashua branch": [42.7654, -71.4676],
    "nashua": [42.7654, -71.4676],
    "utica branch": [43.1009, -75.2327],
    "utica": [43.1009, -75.2327],
    "stamford hub": [41.0534, -73.5387],
    "stamford": [41.0534, -73.5387],
    "albany office": [42.6526, -73.7562],
    "albany office dock": [42.6526, -73.7562],
    "albany": [42.6526, -73.7562],
    "highway 84 east": [41.5206, -73.4209],
    "highway 81 north": [42.1015, -75.9124],
}


def resolve_coords(place_text, fallback):
    key = str(place_text or "").strip().lower()
    for known_key, coords in KNOWN_PLACES.items():
        if known_key in key:
            return list(coords)
    return list(fallback)


def load_shipments():
    if not DATA_FILE.exists():
        return []
    with DATA_FILE.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_shipments(shipments):
    with DATA_FILE.open("w", encoding="utf-8") as f:
        json.dump(shipments, f, indent=2)


def load_inventory():
    if not INVENTORY_FILE.exists():
        return []
    with INVENTORY_FILE.open("r", encoding="utf-8") as f:
        return json.load(f)


def build_inventory_predictions(inventory_items, shipments):
    predictions = []
    for item in inventory_items:
        branch = item["branch"]
        daily_usage = max(1, int(item.get("daily_usage", 1)))
        current_stock = int(item.get("current_stock", 0))
        threshold_days = int(item.get("reorder_threshold_days", 5))

        days_left = round(current_stock / daily_usage, 1)

        # Check shipments heading to this branch
        delayed_shipments = [
            s["id"] for s in shipments
            if s.get("destination", "").lower() == branch.lower()
            and s.get("status") == "Delayed"
        ]
        in_transit_shipments = [
            s["id"] for s in shipments
            if s.get("destination", "").lower() == branch.lower()
            and s.get("status") in ("Created", "Packed", "In Transit")
        ]

        # Risk level & recommendation
        target_14_day_stock = daily_usage * 14
        recommended_qty = max(0, target_14_day_stock - current_stock)

        if days_left <= 3 or (delayed_shipments and days_left <= 7):
            risk = "Critical"
            reason = (
                f"Only {days_left} days left"
                + (f" and shipment {', '.join(delayed_shipments)} is Delayed!" if delayed_shipments else ".")
            )
            action = f"Reorder {recommended_qty} reams immediately"
        elif days_left <= threshold_days:
            risk = "Warning"
            reason = f"Stock drops below {threshold_days}-day buffer ({days_left} days left)."
            action = f"Schedule restock of {recommended_qty} reams"
        else:
            risk = "Healthy"
            reason = f"{days_left} days of supply available."
            action = "No reorder needed right now"

        predictions.append({
            "branch": branch,
            "paper_type": item.get("paper_type", "Paper"),
            "current_stock": current_stock,
            "daily_usage": daily_usage,
            "days_left": days_left,
            "delayed_shipments": delayed_shipments,
            "in_transit_shipments": in_transit_shipments,
            "risk": risk,
            "reason": reason,
            "recommended_reorder": recommended_qty if risk != "Healthy" else 0,
            "action": action,
        })

    order = {"Critical": 0, "Warning": 1, "Healthy": 2}
    predictions.sort(key=lambda p: order.get(p["risk"], 3))
    return predictions


class PaperTrailHandler(BaseHTTPRequestHandler):
    def _send_json(self, payload, status_code=200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_text, status_code=200):
        body = html_text.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        content_length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(content_length)
        return json.loads(raw_body.decode("utf-8"))

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            if not FRONTEND_FILE.exists():
                self._send_html("<h1>Missing frontend/index.html</h1>", 404)
                return
            self._send_html(FRONTEND_FILE.read_text(encoding="utf-8"))
        elif parsed.path == "/api/shipments":
            self._send_json(load_shipments())
        elif parsed.path == "/api/inventory/predictions":
            preds = build_inventory_predictions(load_inventory(), load_shipments())
            self._send_json(preds)
        else:
            self._send_json({"error": "Not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path not in ("/api/shipments/create", "/api/shipments/update"):
            self._send_json({"error": "Not found"}, 404)
            return

        try:
            data = self._read_json_body()
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body"}, 400)
            return

        now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
        shipments = load_shipments()

        if parsed.path == "/api/shipments/create":
            origin = str(data.get("origin", "")).strip()
            destination = str(data.get("destination", "")).strip()
            paper_type = str(data.get("paper_type", "")).strip()
            note = str(data.get("note", "")).strip()

            if not origin or not destination or not paper_type:
                self._send_json(
                    {"error": "Origin, destination, and paper load are required."},
                    400,
                )
                return

            existing_nums = []
            for s in shipments:
                parts = str(s.get("id", "")).split("-")
                if len(parts) == 2 and parts[1].isdigit():
                    existing_nums.append(int(parts[1]))
            next_num = max(existing_nums, default=103) + 1
            new_id = str(data.get("id", "")).strip() or f"DM-{next_num}"

            if any(s.get("id") == new_id for s in shipments):
                self._send_json({"error": f"Shipment {new_id} already exists."}, 400)
                return

            origin_coords = resolve_coords(origin, [41.4089, -75.6624])
            dest_coords = resolve_coords(destination, [42.7654, -71.4676])

            new_shipment = {
                "id": new_id,
                "origin": origin,
                "destination": destination,
                "paper_type": paper_type,
                "status": "Created",
                "location": origin,
                "current_coords": origin_coords,
                "destination_coords": dest_coords,
                "delay_reason": "",
                "updated_at": now_str,
                "history": [
                    {
                        "status": "Created",
                        "location": origin,
                        "note": note or f"New shipment order to {destination}",
                        "timestamp": now_str,
                    }
                ],
            }

            shipments.append(new_shipment)
            save_shipments(shipments)
            self._send_json({"message": "Created", "shipment": new_shipment}, 201)
            return

        # Otherwise: /api/shipments/update
        shipment_id = str(data.get("id", "")).strip()
        new_status = str(data.get("status", "")).strip()
        new_location = str(data.get("location", "")).strip()
        delay_reason = str(data.get("delay_reason", "")).strip()
        note = str(data.get("note", "")).strip()

        if new_status not in ALLOWED_STATUSES:
            self._send_json({"error": "Invalid status value"}, 400)
            return

        if new_status == "Delayed" and not delay_reason:
            delay_reason = note or "Shipment delayed in transit"

        if new_status != "Delayed":
            delay_reason = ""

        target = next((s for s in shipments if s["id"] == shipment_id), None)
        if not target:
            self._send_json({"error": f"Shipment {shipment_id} not found"}, 404)
            return

        target["status"] = new_status
        if new_location:
            target["location"] = new_location
            dest_fallback = target.get("destination_coords") or [42.7654, -71.4676]
            current_fallback = target.get("current_coords") or [41.4089, -75.6624]
            if new_status == "Delivered":
                target["current_coords"] = list(dest_fallback)
            else:
                target["current_coords"] = resolve_coords(new_location, current_fallback)
        elif new_status == "Delivered" and target.get("destination_coords"):
            target["current_coords"] = list(target["destination_coords"])

        target["delay_reason"] = delay_reason
        target["updated_at"] = now_str

        history_note = note or delay_reason or f"Status changed to {new_status}"
        target.setdefault("history", []).append({
            "status": new_status,
            "location": target["location"],
            "note": history_note,
            "timestamp": now_str,
        })

        save_shipments(shipments)
        self._send_json({"message": "Updated", "shipment": target})

    def log_message(self, format, *args):
        return


def run_server(port=8000):
    server = ThreadingHTTPServer(("127.0.0.1", port), PaperTrailHandler)
    print(f"PaperTrail running at http://localhost:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    run_server(8000)