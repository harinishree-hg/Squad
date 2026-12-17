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
