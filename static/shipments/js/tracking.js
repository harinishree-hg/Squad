(() => {
  const result = document.getElementById("tracking-result");
  if (!result) return;

  const indicator = document.getElementById("live-indicator");
  const timeline = document.getElementById("tracking-timeline");
  const trackingId = result.dataset.trackingId;
  const apiUrl = result.dataset.apiUrl;
  const wsPath = result.dataset.wsPath;
  const mapElement = document.getElementById("live-shipment-map");
  const mapEmpty = document.getElementById("live-map-empty");
  const gpsState = document.getElementById("gps-sharing-state");
  let socket;
  let map;
  let marker;
  let latestLiveLocation;
  let trackingActive = false;
  let pollingTimer;
  let reconnectTimer;
  let stopped = false;

  const formatDate = (value) => new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));

  const renderLocation = (location, active) => {
    latestLiveLocation = location;
    trackingActive = Boolean(active);
    gpsState.classList.toggle("is-active", Boolean(active && location && !location.is_stale));
    gpsState.classList.toggle("is-stale", Boolean(location && location.is_stale));
    gpsState.dataset.active = active ? "true" : "false";
    if (active && !location) {
      gpsState.innerHTML = "<span></span>Waiting for driver GPS";
    } else if (active && location && !location.is_stale) {
      gpsState.innerHTML = "<span></span>Live location sharing";
    } else if (location && location.is_stale) {
      gpsState.innerHTML = "<span></span>Last location is stale";
    } else if (location) {
      gpsState.innerHTML = "<span></span>Sharing stopped · last known location";
    } else {
      gpsState.innerHTML = "<span></span>Not currently sharing";
    }

    if (!location) {
      document.getElementById("gps-coordinates").textContent =
        "Location has not been shared yet.";
      document.getElementById("gps-location-time").textContent =
        "No GPS update received";
      document.getElementById("gps-accuracy").textContent = "";
      mapElement.hidden = true;
      mapEmpty.hidden = false;
      mapEmpty.textContent = active
        ? "Waiting for the driver’s first GPS update…"
        : "The map will appear when the driver shares a GPS location.";
      if (map && marker) {
        map.removeLayer(marker);
        marker = undefined;
      }
      return;
    }

    const latitude = Number(location.latitude);
    const longitude = Number(location.longitude);
    if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) return;
    document.getElementById("gps-coordinates").textContent =
      `${latitude.toFixed(6)}, ${longitude.toFixed(6)}`;
    document.getElementById("gps-location-time").textContent =
      `Last update ${formatDate(location.recorded_at)}`;
    document.getElementById("gps-accuracy").textContent =
      `GPS accuracy ±${Number(location.accuracy).toFixed(0)} m`;

    if (!window.L) {
      mapEmpty.hidden = false;
      mapEmpty.textContent = "The map could not load; the GPS coordinates are still available.";
      return;
    }
    mapEmpty.hidden = true;
    mapElement.hidden = false;
    const point = [latitude, longitude];
    if (!map) {
      map = window.L.map(mapElement).setView(point, 15);
      window.L.tileLayer("https://tile.openstreetmap.de/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution:
          '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).addTo(map);
      marker = window.L.circleMarker(point, {
        radius: 9,
        color: "#fff",
        weight: 3,
        fillColor: "#2874e8",
        fillOpacity: 1,
      }).addTo(map).bindPopup(`Shipment ${trackingId}`);
      window.setTimeout(() => map.invalidateSize(), 0);
    } else if (!marker) {
      map.setView(point, 15);
      marker = window.L.circleMarker(point, {
        radius: 9,
        color: "#fff",
        weight: 3,
        fillColor: "#2874e8",
        fillOpacity: 1,
      }).addTo(map).bindPopup(`Shipment ${trackingId}`);
    } else {
      marker.setLatLng(point);
      map.panTo(point, { animate: true, duration: 0.6 });
    }
  };

  const renderHistory = (history) => {
    timeline.replaceChildren();
    if (!history.length) {
      const empty = document.createElement("li");
      empty.className = "muted";
      empty.textContent = "No journey updates yet.";
      timeline.append(empty);
      return;
    }

    history.forEach((item, index) => {
      const row = document.createElement("li");
      row.className = "timeline-item";
      const marker = document.createElement("span");
      marker.className = `timeline-marker${index === history.length - 1 ? " timeline-current" : ""}`;
      const content = document.createElement("div");
      content.className = "timeline-content";
      const heading = document.createElement("div");
      heading.className = "timeline-head";
      const status = document.createElement("strong");
      status.textContent = item.previous_status
        ? `${item.previous_status} → ${item.new_status}`
        : item.new_status;
      const date = document.createElement("time");
      date.textContent = formatDate(item.updated_at);
      heading.append(status, date);
      const location = document.createElement("p");
      location.className = "timeline-location";
      location.textContent = `⌖ ${item.location || "Location not provided"}`;
      content.append(heading, location);
      if (item.remarks) {
        const remarks = document.createElement("p");
        remarks.className = "timeline-remark";
        remarks.textContent = item.remarks;
        content.append(remarks);
      }
      row.append(marker, content);
      timeline.append(row);
    });
  };

  const renderUpdate = (data) => {
    document.getElementById("current-status").textContent = data.status;
    document.getElementById("current-location").textContent =
      `⌖ ${data.current_location || "Location not yet updated"}`;
    document.getElementById("source-branch").textContent = data.source_branch;
    document.getElementById("destination-branch").textContent = data.destination_branch;
    document.getElementById("expected-date").textContent = new Intl.DateTimeFormat(
      undefined,
      { dateStyle: "medium" },
    ).format(new Date(`${data.expected_delivery_date}T00:00:00`));
    renderHistory(data.history);
    renderLocation(data.live_location, data.tracking_active);
  };

  const poll = async () => {
    try {
      const response = await fetch(apiUrl, { headers: { Accept: "application/json" } });
      if (response.ok) renderUpdate(await response.json());
    } catch (error) {
      indicator.classList.add("connection-offline");
      indicator.textContent = "Offline · retrying";
    }
  };

  const startFallback = () => {
    indicator.classList.add("connection-fallback");
    indicator.innerHTML = "<span></span> Reconnecting · checking for updates";
    if (!pollingTimer) {
      poll();
      pollingTimer = window.setInterval(poll, 10000);
    }
    if (!reconnectTimer && !stopped) {
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = undefined;
        connect();
      }, 5000);
    }
  };

  const connect = () => {
    if (stopped) return;
    const scheme = window.location.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(`${scheme}//${window.location.host}${wsPath}`);
    socket.addEventListener("open", () => {
      indicator.className = "connection-state connection-live";
      indicator.innerHTML = "<span></span> Live updates on";
      if (pollingTimer) {
        window.clearInterval(pollingTimer);
        pollingTimer = undefined;
      }
      if (reconnectTimer) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = undefined;
      }
      poll();
    });
    socket.addEventListener("message", (event) => {
      const data = JSON.parse(event.data);
      if (data.tracking_id !== trackingId) return;
      if (data.event === "gps_location" || data.event === "tracking_state") {
        renderLocation(data.live_location, data.tracking_active);
        return;
      }
      renderUpdate(data);
    });
    socket.addEventListener("close", startFallback);
    socket.addEventListener("error", () => socket.close());
  };

  window.addEventListener("beforeunload", () => {
    stopped = true;
    if (pollingTimer) window.clearInterval(pollingTimer);
    if (reconnectTimer) window.clearTimeout(reconnectTimer);
    if (socket && socket.readyState < WebSocket.CLOSING) socket.close();
  });
  const initialLocation = JSON.parse(
    document.getElementById("initial-live-location").textContent,
  );
  renderLocation(initialLocation, gpsState.dataset.active === "true");
  window.setInterval(() => {
    if (
      latestLiveLocation
      && !latestLiveLocation.is_stale
      && Date.now() - new Date(latestLiveLocation.recorded_at).getTime() > 90000
    ) {
      renderLocation({ ...latestLiveLocation, is_stale: true }, trackingActive);
    }
  }, 15000);
  connect();
})();
