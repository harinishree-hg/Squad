(() => {
  const cards = document.querySelectorAll("[data-driver-shipment]");
  const logoutForm = document.querySelector("[data-driver-logout]");
  const csrfToken = document.querySelector(
    ".driver-csrf input[name=csrfmiddlewaretoken]",
  )?.value;
  const sendPost = async (url, values = {}) => {
    const body = new URLSearchParams(values);
    const response = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
        "X-CSRFToken": csrfToken,
      },
      body,
    });
    let data;
    try {
      data = await response.json();
    } catch (error) {
      throw new Error(`The server returned an unreadable response (HTTP ${response.status}).`);
    }
    if (!response.ok) {
      if (response.status === 401) window.location.assign("/driver/login/");
      const error = new Error(data.error || "The server could not complete this request.");
      error.status = response.status;
      throw error;
    }
    return data;
  };

  const distanceInMeters = (first, second) => {
    const radians = (degrees) => degrees * Math.PI / 180;
    const latitudeDelta = radians(second.latitude - first.latitude);
    const longitudeDelta = radians(second.longitude - first.longitude);
    const value = Math.sin(latitudeDelta / 2) ** 2
      + Math.cos(radians(first.latitude))
      * Math.cos(radians(second.latitude))
      * Math.sin(longitudeDelta / 2) ** 2;
    return 6371000 * 2 * Math.atan2(Math.sqrt(value), Math.sqrt(1 - value));
  };

  const describeGpsError = (error) => {
    if (error.code === 1) {
      return "Location permission was denied. Allow location access in your browser settings to share GPS.";
    }
    if (error.code === 2) {
      return "Your device could not determine a location. Check GPS and try again.";
    }
    if (error.code === 3) {
      return "The location request timed out. Waiting for another GPS reading.";
    }
    return "The browser could not read your location.";
  };

  cards.forEach((card) => {
    const startButton = card.querySelector("[data-start]");
    const stopButton = card.querySelector("[data-stop]");
    const status = card.querySelector("[data-gps-status]");
    const coordinates = card.querySelector("[data-gps-coordinates]");
    const accuracy = card.querySelector("[data-gps-accuracy]");
    const startUrl = card.dataset.startUrl;
    const locationUrl = card.dataset.locationUrl;
    const stopUrl = card.dataset.stopUrl;
    let watchId;
    let heartbeat;
    let active = false;
    let sending = false;
    let latestPosition;
    let lastSentPosition;
    let lastSentAt = 0;
    let leavingByLogout = false;

    const showStatus = (message, kind = "") => {
      status.textContent = message;
      status.classList.toggle("is-error", kind === "error");
      status.classList.toggle("is-success", kind === "success");
    };

    const showPosition = (position) => {
      const { latitude, longitude, accuracy: gpsAccuracy } = position.coords;
      coordinates.textContent = `${latitude.toFixed(6)}, ${longitude.toFixed(6)}`;
      accuracy.textContent =
        `Location reading ${new Date(position.timestamp).toLocaleTimeString()} · accuracy ±${Math.round(gpsAccuracy)} m`;
    };

    const sendLocation = async (position, heartbeatUpdate = false) => {
      if (!active || sending || !position) return;
      if (heartbeatUpdate && Date.now() - position.timestamp > 20000) {
        showStatus("Waiting for a fresh GPS fix before sending another update.", "error");
        return;
      }
      const point = {
        latitude: position.coords.latitude,
        longitude: position.coords.longitude,
      };
      const now = Date.now();
      const elapsed = now - lastSentAt;
      const moved = lastSentPosition
        ? distanceInMeters(lastSentPosition, point) >= 5
        : true;
      if (elapsed < 5000 || (!moved && elapsed < 10000 && !heartbeatUpdate)) return;

      sending = true;
      try {
        const data = await sendPost(locationUrl, {
          latitude: point.latitude.toFixed(6),
          longitude: point.longitude.toFixed(6),
          accuracy: position.coords.accuracy.toFixed(2),
        });
        lastSentAt = now;
        lastSentPosition = point;
        const recordedAt = new Date(data.live_location.recorded_at).toLocaleTimeString();
        showStatus(`Live GPS shared at ${recordedAt}.`, "success");
      } catch (error) {
        const stopReason = [403, 404, 409].includes(error.status);
        if (stopReason) {
          stopBrowserWatcher();
          active = false;
          startButton.disabled =
            card.dataset.delivered === "true" || [403, 404].includes(error.status);
          stopButton.disabled = true;
        }
        showStatus(
          stopReason
            ? `Location sharing stopped: ${error.message}`
            : `Location was not sent: ${error.message} Retrying with the next GPS reading.`,
          "error",
        );
      } finally {
        sending = false;
      }
    };

    const stopBrowserWatcher = () => {
      if (watchId !== undefined && navigator.geolocation) {
        navigator.geolocation.clearWatch(watchId);
        watchId = undefined;
      }
      if (heartbeat) {
        window.clearInterval(heartbeat);
        heartbeat = undefined;
      }
    };

    const stopOnPermissionError = async () => {
      stopBrowserWatcher();
      active = false;
      startButton.disabled = false;
      stopButton.disabled = true;
      try {
        await sendPost(stopUrl);
      } catch (error) {
        showStatus("Location permission is off. The server could not confirm the stopped state.", "error");
        return;
      }
    };

    const onPosition = (position) => {
      latestPosition = position;
      showPosition(position);
      sendLocation(position);
    };

    const onPositionError = (error) => {
      showStatus(describeGpsError(error), "error");
      if (error.code === 1) stopOnPermissionError();
    };

    const startBrowserWatcher = () => {
      if (!navigator.geolocation) {
        showStatus("This browser does not support device location.", "error");
        return false;
      }
      try {
        watchId = navigator.geolocation.watchPosition(
          onPosition,
          onPositionError,
          { enableHighAccuracy: true, maximumAge: 5000, timeout: 15000 },
        );
      } catch (error) {
        showStatus(
          "The browser could not start location sharing. Use a secure HTTPS page and allow location access.",
          "error",
        );
        return false;
      }
      heartbeat = window.setInterval(() => {
        if (latestPosition) sendLocation(latestPosition, true);
      }, 10000);
      active = true;
      startButton.disabled = true;
      stopButton.disabled = false;
      showStatus("Waiting for your device’s GPS location…");
      return true;
    };

    startButton.addEventListener("click", async () => {
      startButton.disabled = true;
      showStatus("Starting secure location sharing…");
      try {
        await sendPost(startUrl);
        if (!startBrowserWatcher()) {
          await sendPost(stopUrl);
          startButton.disabled = false;
        }
      } catch (error) {
        startButton.disabled = false;
        showStatus(error.message, "error");
      }
    });

    stopButton.addEventListener("click", async () => {
      stopBrowserWatcher();
      active = false;
      stopButton.disabled = true;
      startButton.disabled = false;
      try {
        await sendPost(stopUrl);
        showStatus("Live location sharing stopped.", "success");
      } catch (error) {
        showStatus(`This device stopped sharing, but the server could not confirm it: ${error.message}`, "error");
      }
    });

    logoutForm?.addEventListener("submit", () => {
      leavingByLogout = true;
      stopBrowserWatcher();
    });

    window.addEventListener("pagehide", () => {
      stopBrowserWatcher();
      if (!active || leavingByLogout || !csrfToken || !navigator.sendBeacon) return;
      const body = new URLSearchParams({ csrfmiddlewaretoken: csrfToken });
      const payload = new Blob([body.toString()], {
        type: "application/x-www-form-urlencoded;charset=UTF-8",
      });
      navigator.sendBeacon(stopUrl, payload);
    });
  });
})();
