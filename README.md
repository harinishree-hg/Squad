# PAPERTRAIL

A Django-based paper shipment tracker for EXCEPTIONS 2026 — Path 4, Checkpoint 1. Staff manage branch shipments and their status history; receivers can track a shipment without signing in and receive live updates over shipment-specific WebSockets.

## Requirements

- Windows 10/11
- Python 3.10 or newer
- PowerShell

## Run locally (Windows PowerShell)

Open PowerShell in `C:\hackthon\Squad`, then run:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

If PowerShell blocks activation, use the venv interpreter directly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

`runserver` serves HTTP and WebSockets through Daphne (included in the installed Django apps). For an explicit ASGI server command, use:

```powershell
daphne -b 127.0.0.1 -p 8000 papertrail.asgi:application
```

Open `http://127.0.0.1:8000/` for public tracking or `http://127.0.0.1:8000/login/` for the staff portal. After signing in, add at least two locations under **Branches**, then create shipments. Tracking IDs are assigned automatically. Staff passwords are created and hashed by Django; there are no default accounts.

The SQLite database is created as `db.sqlite3` in the project directory by `migrate` and persists across server restarts. It is intentionally ignored by Git; commit migrations, not local shipment records.

## Features

- Staff-only dashboard with database-backed status totals, searchable/filterable shipments, and shipment creation/editing.
- Branch directory, protected shipment records, unique tracking IDs, and validated forward status transitions.
- Append-only tracking history with status, location, remarks, and timestamp.
- Public tracking page and read-only JSON fallback endpoint that omit sender/receiver details.
- Shipment-specific Django Channels WebSocket groups, plus automatic API polling and reconnect fallback in the public page.
- SQLite persistence and standard Django authentication, password hashing, CSRF middleware, and form validation.
- Driver accounts, shipment assignment, consent-based device GPS sharing, GPS history, and live customer/admin maps.

## Driver GPS tracking

No additional Python package is required. Leaflet is loaded from its public CDN and map tiles use OpenStreetMap data via `tile.openstreetmap.de`; both require an internet connection.

1. Sign in to `/login/`, open **Drivers**, choose **Register driver**, and give the driver credentials using a secure channel.
2. Open a shipment’s details and use **Driver assignment** to assign an active driver.
3. The driver signs in at `/driver/login/`, opens the assigned route, selects **Start Live Tracking**, and allows location access in the browser. The browser sends actual Geolocation API readings; it does not generate or simulate coordinates.
4. The recipient opens `/`, enters the shipment tracking ID, and sees the location map and last update. Staff can see assigned drivers on **Live tracking** in the admin sidebar.
5. The driver selects **Stop Live Tracking** to stop location updates. Delivered shipments, driver deactivation, and reassignment also close active tracking sessions.

GPS coordinates are retained as shipment location history. The public tracking page displays only the location for the currently assigned driver and the shipment's tracking ID; it does not return the driver's name, contact details, or login information. Anyone who knows a shipment tracking ID can view that shipment's latest and last-known location, so share tracking IDs only with the intended recipient. Map tile requests reveal the displayed map area to the tile provider.

### Testing from a mobile phone

Browser geolocation requires a secure context: use HTTPS on the phone (or `localhost` on the same device). A phone cannot use the development computer's `127.0.0.1` address, and plain HTTP over a LAN does not normally grant location access. Deploy behind HTTPS or use an HTTPS development/port-forwarding URL that supports WebSockets, and set `DJANGO_ALLOWED_HOSTS` to include that hostname. Keep Daphne behind the HTTPS proxy rather than exposing the development server directly.

On the phone, open the HTTPS driver URL, sign in, tap **Start Live Tracking**, and grant the browser's location permission. Check that the latitude/longitude and accuracy appear in the driver page, then open the customer tracking page in another browser session to confirm the map marker and timestamp update. Revoke location permission or tap **Stop Live Tracking** to verify sharing stops. Permission denial, unavailable GPS, network failures, stopped sessions, invalid coordinates, and stale locations have user-visible handling.

This implementation was verified with Django tests for authenticated driver updates, assignment authorization, coordinate validation/storage, shipment-specific WebSocket delivery, stopping and reassignment, and the existing status/history flow. A physical phone/browser GPS permission session was not available in this development environment, so confirm device permission and real satellite/network location on the target phone before relying on live GPS in production. The in-memory Channels layer also requires a single Daphne process; configure a shared channel layer before scaling out.

### GPS routes

- Staff pages: `/dashboard/drivers/`, `/dashboard/drivers/new/`, `/dashboard/live-tracking/`.
- Driver pages: `/driver/login/`, `/driver/`.
- Staff assignment: `POST /dashboard/shipments/<tracking_id>/assign-driver/`.
- Driver APIs (authenticated, assigned shipment only, CSRF-protected):
  - `POST /api/driver/shipments/<shipment_id>/start/`
  - `POST /api/driver/shipments/<shipment_id>/location/`
  - `POST /api/driver/shipments/<shipment_id>/stop/`
- Existing customer data endpoint `/api/shipments/<tracking_id>/` now includes the shipment's current live-location state without exposing driver credentials or contact information.

The default development channel layer is in-memory. Run one Daphne process for local use and the hackathon checkpoint; for multi-process or multi-host deployment, configure a shared Channels layer such as Redis. Before deployment, set `DJANGO_SECRET_KEY` to a private random value, `DJANGO_DEBUG=0`, and `DJANGO_ALLOWED_HOSTS` to the deployment hostnames.

## Tests and checks

```powershell
python manage.py check
python manage.py test shipments
```

The suite covers authentication, actual dashboard counts, shipment creation/tracking ID generation, public-field privacy, invalid transitions, persistent history, and live WebSocket notifications across status changes.

## GitHub submission

The existing Git repository is preserved. From `C:\hackthon\Squad`, review changes and push to the configured remote:

```powershell
git status
git add .
git commit -m "Build PAPERTRAIL shipment tracking system"
git push
```
