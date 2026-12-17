(() => {
  const result = document.getElementById("tracking-result");
  if (!result) return;

  const indicator = document.getElementById("live-indicator");
  const timeline = document.getElementById("tracking-timeline");
  const trackingId = result.dataset.trackingId;
  const apiUrl = result.dataset.apiUrl;
  const wsPath = result.dataset.wsPath;
  let socket;
  let pollingTimer;
  let reconnectTimer;
  let stopped = false;

  const formatDate = (value) => new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));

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
      if (data.tracking_id === trackingId) renderUpdate(data);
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
  connect();
})();
