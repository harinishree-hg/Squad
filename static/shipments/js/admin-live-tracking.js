(() => {
  const source = document.getElementById("live-tracking-data");
  const mapElement = document.getElementById("admin-live-map");
  const mapEmpty = document.getElementById("admin-live-map-empty");
  if (!source || !mapElement || !mapEmpty) return;

  const entries = JSON.parse(source.textContent);
  const markers = new Map();
  const sockets = new Map();
  let map;

  const formatDate = (value) => new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));

  const ensureMap = (location) => {
    if (!window.L) {
      mapEmpty.hidden = false;
      mapEmpty.textContent = "The map library is unavailable. Latest coordinates are still listed below.";
      return false;
    }
    if (!map) {
      const point = [Number(location.latitude), Number(location.longitude)];
      map = window.L.map(mapElement).setView(point, 11);
      window.L.tileLayer("https://tile.openstreetmap.de/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).addTo(map);
      mapElement.hidden = false;
      mapEmpty.hidden = true;
      window.setTimeout(() => map.invalidateSize(), 0);
    }
    return true;
  };

  const renderEntry = (entry) => {
    const row = document.querySelector(`[data-live-entry="${CSS.escape(entry.tracking_id)}"]`);
    if (!row) return;
    const locationCell = row.querySelector("[data-location]");
    const sharingCell = row.querySelector("[data-sharing]");
    const location = entry.live_location;
    if (location) {
      locationCell.firstChild.textContent =
        `${location.latitude}, ${location.longitude}${location.is_stale ? " · stale" : ""}`;
      row.querySelector("[data-updated]").textContent =
        `Last update ${formatDate(location.recorded_at)}`;
      if (ensureMap(location)) {
        const point = [Number(location.latitude), Number(location.longitude)];
        let marker = markers.get(entry.tracking_id);
        if (!marker) {
          marker = window.L.circleMarker(point, {
            radius: 8,
            color: "#fff",
            weight: 3,
            fillColor: entry.tracking_active ? "#16835d" : "#78869a",
            fillOpacity: 1,
          }).addTo(map).bindPopup(
            `${entry.tracking_id} · ${entry.driver_name}`,
          );
          markers.set(entry.tracking_id, marker);
        } else {
          marker.setLatLng(point);
          marker.setStyle({
            fillColor: entry.tracking_active ? "#16835d" : "#78869a",
          });
        }
      }
    } else {
      locationCell.firstChild.textContent = "No GPS update yet";
      row.querySelector("[data-updated]").textContent = "";
      const marker = markers.get(entry.tracking_id);
      if (marker && map) {
        map.removeLayer(marker);
        markers.delete(entry.tracking_id);
      }
    }
    const badge = document.createElement("span");
    badge.className = `status-badge ${entry.tracking_active ? "status-in-transit" : "status-delayed"}`;
    badge.textContent = entry.tracking_active ? "Sharing" : "Stopped";
    sharingCell.replaceChildren(badge);
  };

  const applyUpdate = (entry, data) => {
    if (Object.prototype.hasOwnProperty.call(data, "live_location")) {
      entry.live_location = data.live_location;
    }
    if (Object.prototype.hasOwnProperty.call(data, "tracking_active")) {
      entry.tracking_active = data.tracking_active;
    }
    renderEntry(entry);
  };

  entries.forEach((entry) => {
    renderEntry(entry);
    if (!window.WebSocket) return;
    const connect = () => {
      const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
      const socket = new WebSocket(`${scheme}//${window.location.host}${entry.ws_path}`);
      sockets.set(entry.tracking_id, socket);
      socket.addEventListener("message", (event) => {
        const data = JSON.parse(event.data);
        if (data.tracking_id === entry.tracking_id) applyUpdate(entry, data);
      });
      socket.addEventListener("close", () => {
        if (!document.hidden) {
          window.setTimeout(connect, 5000);
        }
      });
      socket.addEventListener("error", () => socket.close());
    };
    connect();
  });

  if (map && markers.size > 1) {
    map.fitBounds(
      window.L.featureGroup(Array.from(markers.values())).getBounds().pad(0.15),
    );
  }

  const poll = async () => {
    await Promise.all(entries.map(async (entry) => {
      try {
        const response = await fetch(entry.api_path, {
          headers: { Accept: "application/json" },
        });
        if (response.ok) applyUpdate(entry, await response.json());
      } catch (error) {
        mapEmpty.hidden = false;
        mapEmpty.textContent = "Live updates are temporarily unavailable; reconnecting.";
      }
    }));
  };

  window.setInterval(poll, 15000);
  window.addEventListener("beforeunload", () => {
    sockets.forEach((socket) => socket.close());
  });
})();
